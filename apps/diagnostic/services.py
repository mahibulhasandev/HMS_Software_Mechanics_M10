import secrets
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounting.models import (
    Invoice,
    InvoiceItem,
    InvoiceItemStatus,
    InvoiceStatus,
)
from apps.accounting.rls import accounting_rls_context
from .models import (
    DiagnosticReport,
    ReportAccessToken,
    ReportDelivery,
    TestOrder,
    TestOrderItem,
    TestResult,
)

def _invoice_is_fully_paid(invoice):
    return (
        invoice.status == InvoiceStatus.PAID
        and invoice.amount_paid >= invoice.total
    )


@transaction.atomic
def sync_report_release_for_order(test_order_id, hospital_id):
    """
    Release a verified report only when every non-cancelled test item:
    1) has an active Accounting.InvoiceItem, and
    2) belongs to an invoice whose status is PAID and amount_paid >= total.

    InvoiceItem.test_order_item_id is intentionally treated as a UUID reference,
    matching the existing Accounting schema; no Accounting FK is introduced.
    """
    # Canonical lock order: WorkflowInstance -> PatientVisit -> TestOrder -> DiagnosticReport
    visit_id = (
        TestOrder.objects.filter(id=test_order_id, hospital_id=hospital_id)
        .values_list("patient_visit_id", flat=True)
        .first()
    )
    if visit_id:
        from apps.patients.models import PatientVisit
        from apps.workflow.models import WorkflowInstance

        WorkflowInstance.objects.select_for_update().filter(patient_visit_id=visit_id).first()
        PatientVisit.objects.select_for_update().get(pk=visit_id)

    TestOrder.objects.select_for_update().filter(
        id=test_order_id, hospital_id=hospital_id
    ).first()

    try:
        report = (
            DiagnosticReport.objects.select_for_update()
            .get(test_order_id=test_order_id, hospital_id=hospital_id)
        )
    except DiagnosticReport.DoesNotExist:
        return None

    if report.status != DiagnosticReport.Status.VERIFIED:
        return report

    order_items = list(
        TestOrderItem.objects.filter(
            test_order_id=test_order_id,
            hospital_id=hospital_id,
        ).exclude(status=TestOrderItem.Status.CANCELLED)
    )
    if not order_items:
        return report

    item_ids = [item.id for item in order_items]
    with accounting_rls_context(hospital_id):
        invoice_items = list(
            InvoiceItem.objects.filter(
                hospital_id=hospital_id,
                test_order_item_id__in=item_ids,
                status=InvoiceItemStatus.ACTIVE,
            )
            .exclude(invoice__status=InvoiceStatus.VOIDED)
            .select_related("invoice")
        )

        invoice_item_by_test_item = {
            row.test_order_item_id: row for row in invoice_items
        }

        if any(item_id not in invoice_item_by_test_item for item_id in item_ids):
            fully_paid = False
        else:
            invoices = [invoice_item_by_test_item[item_id].invoice for item_id in item_ids]
            fully_paid = all(
                invoice.hospital_id == hospital_id and _invoice_is_fully_paid(invoice)
                for invoice in invoices
            )

    if fully_paid and report.released_at is None:
        report.released_at = timezone.now()
        report.save(update_fields=["released_at"])
        TestOrderItem.objects.filter(
            id__in=item_ids,
            hospital_id=hospital_id,
        ).exclude(status=TestOrderItem.Status.CANCELLED).update(
            status=TestOrderItem.Status.COMPLETED
        )
        sync_test_order_status(test_order_id, hospital_id)

    # Business rule (aligned with Accounting refund policy): once a verified
    # report has been released (released_at is set), it is an immutable clinical
    # record and is NEVER auto-revoked on subsequent invoice refund/status change.
    # Access tokens remain explicitly revocable via revoke-access-tokens.
    return report

@transaction.atomic
def sync_reports_for_invoice(invoice_id, hospital_id):
    """
    Re-evaluate every TestOrder represented by this invoice.
    Called after invoice, invoice-item, or payment changes.
    """
    with accounting_rls_context(hospital_id):
        active_test_item_ids = list(
            InvoiceItem.objects.filter(
                hospital_id=hospital_id,
                invoice_id=invoice_id,
                status=InvoiceItemStatus.ACTIVE,
            )
            .exclude(test_order_item_id__isnull=True)
            .values_list("test_order_item_id", flat=True)
        )

    if not active_test_item_ids:
        return []

    order_ids = (
        TestOrderItem.objects.filter(
            hospital_id=hospital_id,
            id__in=active_test_item_ids,
        )
        .values_list("test_order_id", flat=True)
        .distinct()
    )

    updated = []
    for order_id in order_ids:
        report = sync_report_release_for_order(order_id, hospital_id)
        if report is not None:
            updated.append(report)
    return updated


@transaction.atomic
def submit_report_for_verification(report):
    # Canonical lock order: WorkflowInstance -> PatientVisit -> TestOrder -> DiagnosticReport
    visit_id = (
        TestOrder.objects.filter(id=report.test_order_id, hospital_id=report.hospital_id)
        .values_list("patient_visit_id", flat=True)
        .first()
    )
    if visit_id:
        from apps.patients.models import PatientVisit
        from apps.workflow.models import WorkflowInstance

        WorkflowInstance.objects.select_for_update().filter(patient_visit_id=visit_id).first()
        PatientVisit.objects.select_for_update().get(pk=visit_id)

    order = TestOrder.objects.select_for_update().filter(
        id=report.test_order_id, hospital_id=report.hospital_id
    ).first()
    locked_report = DiagnosticReport.objects.select_for_update().get(
        pk=report.pk,
        hospital_id=report.hospital_id,
    )
    if order is not None and order.status == TestOrder.Status.CANCELLED:
        raise ValidationError({"status": "Cannot submit a report for a cancelled test order."})
    if locked_report.released_at is not None:
        raise ValidationError({"status": "Released diagnostic reports cannot be resubmitted."})
    if locked_report.status not in (
        DiagnosticReport.Status.DRAFT,
        DiagnosticReport.Status.REJECTED,
    ):
        raise ValidationError("Only draft or rejected reports can be submitted for verification.")
    if not locked_report.file_url and not locked_report.summary:
        raise ValidationError("Add a report file or summary before submission.")
    # Audit-preserving policy: retain prior rejection_reason,
    # rejected_by_hospital_user_id, and rejected_at across resubmission.
    locked_report.status = DiagnosticReport.Status.READY_FOR_VERIFICATION
    locked_report.save(update_fields=["status"])
    return locked_report


@transaction.atomic
def reject_report(report, verifier_hospital_user_id, *, reason: str):
    if not isinstance(reason, str) or not reason.strip():
        raise ValidationError({"reason": "Rejection reason must be a non-empty string."})
    clean_reason = reason.strip()

    # Canonical lock order: WorkflowInstance -> PatientVisit -> TestOrder -> DiagnosticReport
    visit_id = (
        TestOrder.objects.filter(id=report.test_order_id, hospital_id=report.hospital_id)
        .values_list("patient_visit_id", flat=True)
        .first()
    )
    if visit_id:
        from apps.patients.models import PatientVisit
        from apps.workflow.models import WorkflowInstance

        WorkflowInstance.objects.select_for_update().filter(patient_visit_id=visit_id).first()
        PatientVisit.objects.select_for_update().get(pk=visit_id)

    order = TestOrder.objects.select_for_update().filter(
        id=report.test_order_id, hospital_id=report.hospital_id
    ).first()
    locked_report = DiagnosticReport.objects.select_for_update().get(
        pk=report.pk,
        hospital_id=report.hospital_id,
    )
    if order is not None and order.status == TestOrder.Status.CANCELLED:
        raise ValidationError({"status": "Cannot reject a report for a cancelled test order."})
    if locked_report.released_at is not None:
        raise ValidationError({"status": "Released diagnostic reports cannot be rejected."})
    if locked_report.status != DiagnosticReport.Status.READY_FOR_VERIFICATION:
        raise ValidationError({"status": "Only reports awaiting verification can be rejected."})

    locked_report.status = DiagnosticReport.Status.REJECTED
    locked_report.rejection_reason = clean_reason
    locked_report.rejected_by_hospital_user_id = verifier_hospital_user_id
    locked_report.rejected_at = timezone.now()
    locked_report.save(update_fields=[
        "status",
        "rejection_reason",
        "rejected_by_hospital_user_id",
        "rejected_at",
    ])
    return locked_report


def _ensure_items_cancellable(order, items):
    if not items:
        return

    item_ids = [item.id for item in items]
    if TestResult.objects.filter(
        hospital_id=order.hospital_id,
        test_order_item_id__in=item_ids,
    ).exists():
        raise ValidationError({
            "results": "Cannot cancel diagnostic test items after results have been entered."
        })

    if (
        DiagnosticReport.objects.filter(
            hospital_id=order.hospital_id,
            test_order_id=order.id,
        )
        .filter(
            Q(status=DiagnosticReport.Status.VERIFIED)
            | Q(released_at__isnull=False)
        )
        .exists()
    ):
        raise ValidationError({
            "report": "Cannot cancel diagnostic test items after a report has been verified or released."
        })

    with accounting_rls_context(order.hospital_id):
        if (
            InvoiceItem.objects.filter(
                hospital_id=order.hospital_id,
                test_order_item_id__in=item_ids,
                status=InvoiceItemStatus.ACTIVE,
            )
            .exclude(invoice__status=InvoiceStatus.VOIDED)
            .exists()
        ):
            raise ValidationError({
                "billing": "Cannot cancel diagnostic test items that are attached to an active invoice."
            })


@transaction.atomic
def cancel_test_order(
    test_order_id,
    hospital_id,
    *,
    reason: str,
    actor_user=None,
    actor_employee=None,
    processed_by_hospital_user_id=None,
):
    if not isinstance(reason, str) or not reason.strip():
        raise ValidationError({"reason": "Cancellation reason must be a non-empty string."})
    clean_reason = reason.strip()

    visit_id = (
        TestOrder.objects.filter(pk=test_order_id, hospital_id=hospital_id)
        .values_list("patient_visit_id", flat=True)
        .first()
    )
    if visit_id:
        from apps.patients.models import PatientVisit
        from apps.workflow.models import WorkflowInstance

        WorkflowInstance.objects.select_for_update().filter(patient_visit_id=visit_id).first()
        PatientVisit.objects.select_for_update().get(pk=visit_id)

    order = TestOrder.objects.select_for_update().get(pk=test_order_id, hospital_id=hospital_id)
    if order.status == TestOrder.Status.COMPLETED:
        raise ValidationError({"status": "Cannot cancel a completed diagnostic test order."})
    if order.status == TestOrder.Status.CANCELLED:
        raise ValidationError({"status": "Diagnostic test order is already cancelled."})

    items = list(
        TestOrderItem.objects.select_for_update()
        .filter(test_order_id=order.id, hospital_id=hospital_id)
        .order_by("id")
    )
    eligible_items = [item for item in items if item.status != TestOrderItem.Status.CANCELLED]
    _ensure_items_cancellable(order, eligible_items)

    for item in eligible_items:
        item.status = TestOrderItem.Status.CANCELLED
        item.processed_by_hospital_user_id = processed_by_hospital_user_id
        item.save(update_fields=["status", "processed_by_hospital_user_id"])

    order.status = TestOrder.Status.CANCELLED
    order.save(update_fields=["status"])

    from apps.workflow.integrations import on_diagnostic_order_status_changed

    on_diagnostic_order_status_changed(
        order,
        reason=clean_reason,
        actor_user=actor_user,
        actor_employee=actor_employee,
    )
    return order


@transaction.atomic
def verify_report(report, verifier_hospital_user_id):
    # Canonical lock order: WorkflowInstance -> PatientVisit -> TestOrder -> DiagnosticReport
    visit_id = (
        TestOrder.objects.filter(id=report.test_order_id, hospital_id=report.hospital_id)
        .values_list("patient_visit_id", flat=True)
        .first()
    )
    if visit_id:
        from apps.patients.models import PatientVisit
        from apps.workflow.models import WorkflowInstance

        WorkflowInstance.objects.select_for_update().filter(patient_visit_id=visit_id).first()
        PatientVisit.objects.select_for_update().get(pk=visit_id)

    order = TestOrder.objects.select_for_update().filter(
        id=report.test_order_id, hospital_id=report.hospital_id
    ).first()

    locked_report = DiagnosticReport.objects.select_for_update().get(
        pk=report.pk, hospital_id=report.hospital_id
    )
    if order is not None and order.status == TestOrder.Status.CANCELLED:
        raise ValidationError("Cannot verify a report for a cancelled test order.")
    if locked_report.status != DiagnosticReport.Status.READY_FOR_VERIFICATION:
        raise ValidationError("Only reports awaiting verification can be verified.")
    if not locked_report.file_url and not locked_report.summary:
        raise ValidationError("Add a report file or summary before verification.")

    locked_report.status = DiagnosticReport.Status.VERIFIED
    locked_report.verified_by_hospital_user_id = verifier_hospital_user_id
    locked_report.verified_at = timezone.now()
    locked_report.save(update_fields=[
        "status",
        "verified_by_hospital_user_id",
        "verified_at",
    ])

    return sync_report_release_for_order(locked_report.test_order_id, locked_report.hospital_id)


@transaction.atomic
def issue_report_access_token(report, created_by_hospital_user_id=None, ttl_days=7):
    if report.released_at is None or report.status != DiagnosticReport.Status.VERIFIED:
        raise ValidationError("Only a verified and fully paid report can be shared.")
    if ttl_days <= 0:
        raise ValidationError("Token lifetime must be greater than zero.")

    raw_token = secrets.token_urlsafe(32)
    token = ReportAccessToken.objects.create(
        hospital_id=report.hospital_id,
        report=report,
        token_hash=ReportAccessToken.hash_token(raw_token),
        expires_at=timezone.now() + timedelta(days=ttl_days),
        created_by_hospital_user_id=created_by_hospital_user_id,
    )
    return token, raw_token


def resolve_report_access_token(raw_token):
    if not raw_token or not isinstance(raw_token, str):
        raise ValidationError("A valid access token is required.")

    token_hash = ReportAccessToken.hash_token(raw_token)
    try:
        token = (
            ReportAccessToken.objects.select_related("report")
            .get(token_hash=token_hash)
        )
    except ReportAccessToken.DoesNotExist:
        raise ValidationError("Invalid or expired report link.")

    report = token.report
    if (
        not token.is_valid()
        or report is None
        or token.hospital_id != report.hospital_id
        or report.status != DiagnosticReport.Status.VERIFIED
        or report.released_at is None
    ):
        raise ValidationError("Invalid or expired report link.")

    return report


@transaction.atomic
def record_report_delivery(
    report,
    method,
    delivered_by_hospital_user_id=None,
    delivered_to="",
    notes="",
):
    if report.released_at is None or report.status != DiagnosticReport.Status.VERIFIED:
        raise ValidationError("A report cannot be delivered before verification and full payment.")

    if method not in ReportDelivery.Method.values:
        raise ValidationError("Unsupported report delivery method.")

    return ReportDelivery.objects.create(
        hospital_id=report.hospital_id,
        report=report,
        method=method,
        delivered_by_hospital_user_id=delivered_by_hospital_user_id,
        delivered_to=delivered_to,
        notes=notes,
    )


@transaction.atomic
def attach_test_order_to_invoice(test_order, invoice_id, department_id):
    """
    Add every non-cancelled item from a TestOrder to an existing Accounting Invoice.
    Delegates to Accounting's authoritative post_test_order_to_invoice() service
    to preserve global lock order and centralized invoice recalculation.
    """
    from apps.accounting.services import post_test_order_to_invoice

    manual_items = TestOrderItem.objects.filter(
        hospital_id=test_order.hospital_id,
        test_order=test_order,
        diagnostic_test__isnull=True,
    ).exclude(status=TestOrderItem.Status.CANCELLED)
    if manual_items.exists():
        raise ValidationError(
            "Manual diagnostic test items cannot be invoiced until billing supports manual tests."
        )

    return post_test_order_to_invoice(
        test_order=test_order,
        invoice_id=invoice_id,
        department_id=department_id,
    )
@transaction.atomic
def sync_test_order_status(test_order_id, hospital_id):
    """
    Keep TestOrder.status synchronized with its TestOrderItem statuses
    within the same hospital, and notify WorkflowOrchestrator.
    """
    visit_id = (
        TestOrder.objects.filter(id=test_order_id, hospital_id=hospital_id)
        .values_list("patient_visit_id", flat=True)
        .first()
    )
    if visit_id:
        from apps.patients.models import PatientVisit
        from apps.workflow.models import WorkflowInstance

        WorkflowInstance.objects.select_for_update().filter(patient_visit_id=visit_id).first()
        PatientVisit.objects.select_for_update().get(pk=visit_id)

    try:
        order = (
            TestOrder.objects.select_for_update()
            .get(id=test_order_id, hospital_id=hospital_id)
        )
    except TestOrder.DoesNotExist:
        return None

    items = list(
        TestOrderItem.objects.filter(
            test_order_id=test_order_id,
            hospital_id=hospital_id,
        )
    )
    if not items:
        return order

    if all(item.status == TestOrderItem.Status.CANCELLED for item in items):
        target_status = TestOrder.Status.CANCELLED
    else:
        active_items = [
            item for item in items if item.status != TestOrderItem.Status.CANCELLED
        ]
        statuses = {item.status for item in active_items}
        if statuses == {TestOrderItem.Status.COMPLETED}:
            target_status = TestOrder.Status.COMPLETED
        elif (
            TestOrderItem.Status.PROCESSING in statuses
            or TestOrderItem.Status.COMPLETED in statuses
        ):
            target_status = TestOrder.Status.PROCESSING
        elif TestOrderItem.Status.SAMPLE_COLLECTED in statuses:
            target_status = TestOrder.Status.SAMPLE_COLLECTED
        else:
            target_status = TestOrder.Status.PENDING

    if order.status != target_status:
        order.status = target_status
        order.save(update_fields=["status"])
        from apps.workflow.integrations import on_diagnostic_order_status_changed

        on_diagnostic_order_status_changed(order)
    return order
