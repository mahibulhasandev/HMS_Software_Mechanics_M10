import secrets
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounting.models import (
    Invoice,
    InvoiceItem,
    InvoiceItemStatus,
    InvoiceStatus,
)
from .models import (
    DiagnosticReport,
    ReportAccessToken,
    ReportDelivery,
    TestOrder,
    TestOrderItem,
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
    invoice_items = list(
        InvoiceItem.objects.filter(
            hospital_id=hospital_id,
            test_order_item_id__in=item_ids,
            status=InvoiceItemStatus.ACTIVE,
        ).select_related("invoice")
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
    elif not fully_paid and report.released_at is not None:
        report.released_at = None
        report.save(update_fields=["released_at"])
        ReportAccessToken.objects.filter(
            report=report,
            hospital_id=hospital_id,
            revoked_at__isnull=True,
        ).update(revoked_at=timezone.now())

    return report

@transaction.atomic
def sync_reports_for_invoice(invoice_id, hospital_id):
    """
    Re-evaluate every TestOrder represented by this invoice.
    Called after invoice, invoice-item, or payment changes.
    """
    active_test_item_ids = InvoiceItem.objects.filter(
        hospital_id=hospital_id,
        invoice_id=invoice_id,
        status=InvoiceItemStatus.ACTIVE,
    ).exclude(test_order_item_id__isnull=True).values_list(
        "test_order_item_id", flat=True
    )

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
    if report.status != DiagnosticReport.Status.DRAFT:
        raise ValidationError("Only draft reports can be submitted for verification.")
    if not report.file_url and not report.summary:
        raise ValidationError("Add a report file or summary before submission.")
    report.status = DiagnosticReport.Status.READY_FOR_VERIFICATION
    report.save(update_fields=["status"])
    return report


@transaction.atomic
def verify_report(report, verifier_hospital_user_id):
    if report.status != DiagnosticReport.Status.READY_FOR_VERIFICATION:
        raise ValidationError("Only reports awaiting verification can be verified.")
    if not report.file_url and not report.summary:
        raise ValidationError("Add a report file or summary before verification.")

    report.status = DiagnosticReport.Status.VERIFIED
    report.verified_by_hospital_user_id = verifier_hospital_user_id
    report.verified_at = timezone.now()
    report.save(update_fields=[
        "status",
        "verified_by_hospital_user_id",
        "verified_at",
    ])

    return sync_report_release_for_order(report.test_order_id, report.hospital_id)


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
    The Accounting schema stores test_order_item_id as UUID, so that contract is
    preserved. Invoice totals are updated here because the supplied Accounting
    app currently has no invoice-line posting service.
    """
    try:
        invoice = Invoice.objects.select_for_update().get(
            id=invoice_id,
            hospital_id=test_order.hospital_id,
        )
    except (Invoice.DoesNotExist, DjangoValidationError):
        raise ValidationError("Invoice was not found in this hospital.")

    if invoice.status not in (InvoiceStatus.DRAFT, InvoiceStatus.ISSUED):
        raise ValidationError("Only draft or issued invoices can receive new test items.")

    if not test_order.patient_id:
        raise ValidationError("The TestOrder must be linked to a patient.")
    if invoice.patient_id and invoice.patient_id != test_order.patient_id:
        raise ValidationError("Invoice and TestOrder must belong to the same patient.")
    if test_order.patient_visit_id and invoice.patient_visit_id and (
        invoice.patient_visit_id != test_order.patient_visit_id
    ):
        raise ValidationError("Invoice and TestOrder must belong to the same patient visit.")
    if not invoice.patient_id:
        invoice.patient_id = test_order.patient_id
    if test_order.patient_visit_id and not invoice.patient_visit_id:
        invoice.patient_visit_id = test_order.patient_visit_id

    if not department_id:
        raise ValidationError("Diagnostic department_id is required for the invoice line.")

    order_items = list(
        TestOrderItem.objects.select_for_update()
        .select_related("diagnostic_test")
        .filter(
            hospital_id=test_order.hospital_id,
            test_order=test_order,
        )
        .exclude(status=TestOrderItem.Status.CANCELLED)
    )
    if not order_items:
        raise ValidationError("This TestOrder has no billable test items.")

    created_items = []
    added_subtotal = Decimal("0.00")

    for order_item in order_items:
        existing = InvoiceItem.objects.filter(
            hospital_id=test_order.hospital_id,
            test_order_item_id=order_item.id,
            status=InvoiceItemStatus.ACTIVE,
        ).first()

        if existing:
            if existing.invoice_id != invoice.id:
                raise ValidationError(
                    "A TestOrderItem is already attached to another active invoice."
                )
            continue

        line_total = order_item.price_at_order
        invoice_item = InvoiceItem.objects.create(
            hospital_id=test_order.hospital_id,
            invoice=invoice,
            department_id=department_id,
            test_order_item_id=order_item.id,
            description=order_item.diagnostic_test.name,
            quantity=1,
            unit_price=order_item.price_at_order,
            line_total=line_total,
            status=InvoiceItemStatus.ACTIVE,
        )
        created_items.append(invoice_item)
        added_subtotal += line_total

    if added_subtotal:
        new_subtotal = invoice.subtotal + added_subtotal
        new_total = new_subtotal - invoice.discount
        if new_total < 0:
            raise ValidationError("Invoice discount cannot exceed the new subtotal.")
        invoice.subtotal = new_subtotal
        invoice.total = new_total
        invoice.save(update_fields=["patient_id", "patient_visit_id", "subtotal", "total"])
    elif not invoice.patient_id or (test_order.patient_visit_id and not invoice.patient_visit_id):
        invoice.save(update_fields=["patient_id", "patient_visit_id"])

    return invoice, created_items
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