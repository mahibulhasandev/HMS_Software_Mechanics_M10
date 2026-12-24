from decimal import Decimal, InvalidOperation
import uuid

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounting.models import (
    Account,
    Expense,
    ExpenseCategory,
    ExpenseStatus,
    IncomeCategory,
    Invoice,
    InvoiceItem,
    InvoiceItemStatus,
    InvoiceStatus,
    Payment,
    PaymentKind,
    PaymentMethod,
    PaymentStatus,
    Transaction,
    TransactionType,
)
from apps.accounting.rls import accounting_rls_context, normalize_hospital_uuid
from apps.patients.models import PatientVisit
from apps.workflow.models import WorkflowInstance, WorkflowTask


def _lock_visit_and_workflow(hospital_id, patient_visit_id):
    """
    Acquires row locks in canonical global order:
    WorkflowInstance -> PatientVisit -> WorkflowTask (ordered by id)
    """
    if not patient_visit_id:
        return None, None
    wf = (
        WorkflowInstance.objects.select_for_update()
        .filter(hospital_id=hospital_id, patient_visit_id=patient_visit_id)
        .first()
    )
    visit = PatientVisit.objects.select_for_update().get(
        pk=patient_visit_id,
        hospital_id=hospital_id,
    )
    if wf is not None:
        list(WorkflowTask.objects.select_for_update().filter(workflow=wf).order_by("id"))
    return wf, visit


def _generate_invoice_number() -> str:
    return f"INV-{timezone.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"


@transaction.atomic
def recalculate_invoice_totals(invoice: Invoice) -> Invoice:
    """
    Authoritative Decimal-only invoice subtotal & total recalculation.
    Expects `invoice` to already be locked via select_for_update() inside transaction.atomic().
    """
    with accounting_rls_context(invoice.hospital_id):
        agg = InvoiceItem.objects.filter(
            hospital_id=invoice.hospital_id,
            invoice=invoice,
            status=InvoiceItemStatus.ACTIVE,
        ).aggregate(total_sum=Coalesce(Sum("line_total"), Decimal("0.00")))

        subtotal = agg["total_sum"]
        total = subtotal - invoice.discount
        if total < Decimal("0.00"):
            raise ValidationError({"discount": "Invoice discount cannot exceed subtotal."})

        invoice.subtotal = subtotal
        invoice.total = total
        invoice.save(update_fields=["subtotal", "total"])
        return invoice


@transaction.atomic
def recalculate_invoice_settlement(invoice: Invoice) -> Invoice:
    """
    Recalculates Invoice.amount_paid and Invoice.status from confirmed COMPLETED
    PAYMENT records minus confirmed COMPLETED REFUND records.
    Expects `invoice` to be locked via select_for_update().
    Does not mutate InvoiceItems or recalculate subtotal/total.
    """
    with accounting_rls_context(invoice.hospital_id):
        paid_agg = Payment.objects.filter(
            hospital_id=invoice.hospital_id,
            invoice=invoice,
            kind=PaymentKind.PAYMENT,
            status=PaymentStatus.COMPLETED,
        ).aggregate(paid_sum=Coalesce(Sum("amount"), Decimal("0.00")))

        refund_agg = Payment.objects.filter(
            hospital_id=invoice.hospital_id,
            invoice=invoice,
            kind=PaymentKind.REFUND,
            status=PaymentStatus.COMPLETED,
        ).aggregate(refund_sum=Coalesce(Sum("amount"), Decimal("0.00")))

        gross_paid = paid_agg["paid_sum"]
        refunded_total = refund_agg["refund_sum"]
        amount_paid = gross_paid - refunded_total
        if amount_paid < Decimal("0.00"):
            raise ValidationError({"amount": "Net invoice amount paid cannot be negative."})
        if amount_paid > invoice.total:
            raise ValidationError({"amount": "Confirmed payments cannot exceed invoice total."})

        new_status = invoice.status
        if invoice.status in (InvoiceStatus.ISSUED, InvoiceStatus.PARTIALLY_PAID, InvoiceStatus.PAID):
            if amount_paid == Decimal("0.00"):
                new_status = InvoiceStatus.ISSUED
            elif amount_paid < invoice.total:
                new_status = InvoiceStatus.PARTIALLY_PAID
            else:
                new_status = InvoiceStatus.PAID

        invoice.amount_paid = amount_paid
        invoice.status = new_status
        invoice.save(update_fields=["amount_paid", "status"])
        return invoice


def _is_visit_billing_settled(hospital_id, patient_visit_id) -> bool:
    """
    Visit-level billing settlement policy (must run inside accounting_rls_context):
    - At least one non-VOIDED invoice exists.
    - Every non-VOIDED invoice is PAID.
    - No DRAFT, ISSUED, or PARTIALLY_PAID invoice remains.
    """
    if not patient_visit_id:
        return False

    non_voided = list(
        Invoice.objects.select_for_update()
        .filter(hospital_id=hospital_id, patient_visit_id=patient_visit_id)
        .exclude(status=InvoiceStatus.VOIDED)
        .order_by("id")
    )
    if not non_voided:
        return False
    return all(inv.status == InvoiceStatus.PAID for inv in non_voided)


def _validate_payment_amount(amount) -> Decimal:
    if isinstance(amount, bool) or isinstance(amount, float):
        raise ValidationError({"amount": "Payment amount must be a Decimal or string, not float or bool."})
    try:
        amount_dec = amount if isinstance(amount, Decimal) else Decimal(str(amount))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError({"amount": "Invalid payment amount."})
    if not amount_dec.is_finite():
        raise ValidationError({"amount": "Payment amount must be finite."})
    if amount_dec <= Decimal("0.00"):
        raise ValidationError({"amount": "Payment amount must be greater than zero."})
    if amount_dec.quantize(Decimal("0.01")) != amount_dec:
        raise ValidationError({"amount": "Payment amount cannot have more than two decimal places."})
    return amount_dec


def _validate_payment_idempotency_match(existing: Payment, *, invoice_id, account_id, amount_dec: Decimal, method: str):
    if (
        str(existing.invoice_id) != str(invoice_id)
        or str(existing.account_id) != str(account_id)
        or existing.amount != amount_dec
        or existing.method != method
    ):
        raise ValidationError(
            {"idempotency_key": "Idempotency key already used with different payment parameters."}
        )


@transaction.atomic
def record_invoice_payment(
    *,
    hospital_id,
    invoice_id,
    account_id,
    amount,
    method,
    received_by_hospital_user_id,
    idempotency_key,
    income_category_id=None,
    paid_at=None,
    reference_no="",
    description="",
) -> tuple[Payment, bool]:
    """
    Records a confirmed PAYMENT, creates its append-only INCOME Transaction,
    updates Invoice settlement atomically, and emits accounting.payment_recorded
    to WorkflowOrchestrator in the same outer transaction.
    """
    hospital_id = normalize_hospital_uuid(hospital_id)
    amount_dec = _validate_payment_amount(amount)

    clean_key = str(idempotency_key).strip() if idempotency_key is not None else ""
    if not clean_key:
        raise ValidationError({"idempotency_key": "Idempotency key is required."})
    if len(clean_key) > 160:
        raise ValidationError({"idempotency_key": "Idempotency key must be at most 160 characters."})

    if method not in PaymentMethod.values:
        raise ValidationError({"method": f"Invalid payment method '{method}'."})

    if not received_by_hospital_user_id:
        raise ValidationError({"received_by_hospital_user_id": "Receiver user ID is required."})
    try:
        receiver_uuid = uuid.UUID(str(received_by_hospital_user_id))
    except (ValueError, TypeError, AttributeError):
        raise ValidationError({"received_by_hospital_user_id": "Invalid receiver user UUID."})

    with accounting_rls_context(hospital_id):
        invoice_ref = Invoice.objects.filter(id=invoice_id, hospital_id=hospital_id).first()
        if not invoice_ref:
            raise ValidationError({"invoice_id": "Invoice was not found in this hospital."})
        existing = Payment.objects.filter(hospital_id=hospital_id, idempotency_key=clean_key).first()
        if existing is not None:
            _validate_payment_idempotency_match(
                existing,
                invoice_id=invoice_ref.id,
                account_id=account_id,
                amount_dec=amount_dec,
                method=method,
            )
            return existing, False

    _, locked_visit = _lock_visit_and_workflow(hospital_id, invoice_ref.patient_visit_id)
    if locked_visit is not None and locked_visit.status == PatientVisit.Status.CANCELLED:
        raise ValidationError({
            "patient_visit_id": "Cannot record payment for a cancelled patient visit."
        })

    effective_paid_at = paid_at or timezone.now()
    is_visit_settled = False
    patient_visit_id = invoice_ref.patient_visit_id

    with accounting_rls_context(hospital_id):
        if patient_visit_id:
            visit_invoices = list(
                Invoice.objects.select_for_update()
                .filter(hospital_id=hospital_id, patient_visit_id=patient_visit_id)
                .order_by("id")
            )
            invoice = next((inv for inv in visit_invoices if str(inv.id) == str(invoice_id)), None)
            if invoice is None:
                raise ValidationError({"invoice_id": "Invoice was not found in this hospital."})
        else:
            invoice = Invoice.objects.select_for_update().get(id=invoice_id, hospital_id=hospital_id)

        account = Account.objects.select_for_update().filter(id=account_id, hospital_id=hospital_id).first()
        if not account:
            raise ValidationError({"account_id": "Account was not found in this hospital."})
        if not account.is_active:
            raise ValidationError({"account_id": "Cannot record payment using an inactive account."})

        income_category = None
        if income_category_id is not None:
            income_category = IncomeCategory.objects.filter(
                id=income_category_id, hospital_id=hospital_id
            ).first()
            if not income_category:
                raise ValidationError({"income_category_id": "Income category was not found in this hospital."})

        existing = (
            Payment.objects.select_for_update()
            .filter(hospital_id=hospital_id, idempotency_key=clean_key)
            .first()
        )
        if existing is not None:
            _validate_payment_idempotency_match(
                existing,
                invoice_id=invoice.id,
                account_id=account.id,
                amount_dec=amount_dec,
                method=method,
            )
            return existing, False

        if invoice.status not in (InvoiceStatus.ISSUED, InvoiceStatus.PARTIALLY_PAID):
            raise ValidationError(
                {"status": f"Cannot record payment on an invoice with status '{invoice.status}'."}
            )

        recalculate_invoice_settlement(invoice)
        outstanding = invoice.total - invoice.amount_paid
        if outstanding <= Decimal("0.00") or amount_dec > outstanding:
            raise ValidationError({"amount": "Payment amount exceeds remaining invoice balance."})

        try:
            with transaction.atomic():
                payment = Payment.objects.create(
                    hospital_id=hospital_id,
                    invoice=invoice,
                    account=account,
                    received_by_hospital_user_id=receiver_uuid,
                    refunded_payment=None,
                    amount=amount_dec,
                    method=method,
                    kind=PaymentKind.PAYMENT,
                    status=PaymentStatus.COMPLETED,
                    reference_no=reference_no or "",
                    idempotency_key=clean_key,
                    paid_at=effective_paid_at,
                )
        except IntegrityError:
            existing = Payment.objects.select_for_update().get(
                hospital_id=hospital_id,
                idempotency_key=clean_key,
            )
            _validate_payment_idempotency_match(
                existing,
                invoice_id=invoice.id,
                account_id=account.id,
                amount_dec=amount_dec,
                method=method,
            )
            return existing, False

        Transaction.objects.create(
            hospital_id=hospital_id,
            account=account,
            income_category=income_category,
            payment=payment,
            transaction_type=TransactionType.INCOME,
            amount=amount_dec,
            transaction_date=(
                effective_paid_at.date() if hasattr(effective_paid_at, "date") else effective_paid_at
            ),
            description=description or f"Payment for {invoice.invoice_number}",
        )

        recalculate_invoice_settlement(invoice)
        is_visit_settled = _is_visit_billing_settled(hospital_id, patient_visit_id)

    if patient_visit_id:
        from apps.workflow.integrations import on_invoice_payment_recorded

        on_invoice_payment_recorded(
            hospital_id=hospital_id,
            patient_visit_id=patient_visit_id,
            invoice_id=invoice.id,
            payment_id=payment.id,
            is_visit_settled=is_visit_settled,
        )

    return payment, True


@transaction.atomic
def create_visit_invoice(
    *,
    hospital_id,
    patient_visit_id,
    created_by_hospital_user_id,
    discount: Decimal = Decimal("0.00"),
    allow_multiple: bool = False,
    invoice_number: str | None = None,
) -> Invoice:
    """
    Creates a DRAFT Invoice anchored to a hospital and PatientVisit.
    Derives patient_id from the validated PatientVisit.
    """
    hospital_id = normalize_hospital_uuid(hospital_id)
    if not patient_visit_id:
        raise ValidationError({"patient_visit_id": "PatientVisit ID is required."})
    if not created_by_hospital_user_id:
        raise ValidationError({"created_by_hospital_user_id": "Creator hospital user ID is required."})

    discount = Decimal(str(discount))
    if discount < Decimal("0.00"):
        raise ValidationError({"discount": "Discount cannot be negative."})

    try:
        _, visit = _lock_visit_and_workflow(hospital_id, patient_visit_id)
    except (PatientVisit.DoesNotExist, DjangoValidationError):
        raise ValidationError({"patient_visit_id": "PatientVisit not found in this hospital."})

    if visit.status == PatientVisit.Status.CANCELLED:
        raise ValidationError({
            "patient_visit_id": "Cannot create an invoice for a cancelled patient visit."
        })

    with accounting_rls_context(hospital_id):
        if not allow_multiple:
            existing_open = Invoice.objects.filter(
                hospital_id=hospital_id,
                patient_visit_id=visit.id,
                status__in=[InvoiceStatus.DRAFT, InvoiceStatus.ISSUED, InvoiceStatus.PARTIALLY_PAID],
            ).exists()
            if existing_open:
                raise ValidationError({
                    "patient_visit_id": "An active invoice already exists for this patient visit."
                })

        return Invoice.objects.create(
            hospital_id=hospital_id,
            patient_id=visit.patient_id,
            patient_visit_id=visit.id,
            created_by_hospital_user_id=created_by_hospital_user_id,
            invoice_number=invoice_number or _generate_invoice_number(),
            subtotal=Decimal("0.00"),
            discount=discount,
            total=Decimal("0.00"),
            amount_paid=Decimal("0.00"),
            status=InvoiceStatus.DRAFT,
            issued_at=timezone.now(),
        )


@transaction.atomic
def update_draft_invoice_discount(*, invoice_id, hospital_id, discount: Decimal) -> Invoice:
    """
    Updates discount on a DRAFT invoice and recalculates totals.
    Rejects non-DRAFT (e.g. ISSUED, PAID, VOIDED) invoices.
    """
    hospital_id = normalize_hospital_uuid(hospital_id)
    discount = Decimal(str(discount))
    if discount < Decimal("0.00"):
        raise ValidationError({"discount": "Discount cannot be negative."})

    with accounting_rls_context(hospital_id):
        invoice_ref = Invoice.objects.filter(id=invoice_id, hospital_id=hospital_id).first()
    if not invoice_ref:
        raise ValidationError({"invoice_id": "Invoice was not found in this hospital."})

    if invoice_ref.patient_visit_id:
        _, visit = _lock_visit_and_workflow(hospital_id, invoice_ref.patient_visit_id)
        if visit.status == PatientVisit.Status.CANCELLED:
            raise ValidationError({
                "patient_visit_id": "Cannot update discount for a cancelled patient visit."
            })

    with accounting_rls_context(hospital_id):
        invoice = Invoice.objects.select_for_update().get(id=invoice_id, hospital_id=hospital_id)
        if invoice.status != InvoiceStatus.DRAFT:
            raise ValidationError({"status": f"Cannot modify a {invoice.status} invoice."})

        invoice.discount = discount
        invoice.save(update_fields=["discount"])
        return recalculate_invoice_totals(invoice)


@transaction.atomic
def issue_invoice(*, invoice_id, hospital_id) -> Invoice:
    """
    Transitions a DRAFT invoice to ISSUED (or directly to PAID if active items exist
    and the net total is 0.00 after discount). Rejects empty 0-item draft invoices.
    """
    hospital_id = normalize_hospital_uuid(hospital_id)
    with accounting_rls_context(hospital_id):
        invoice_ref = Invoice.objects.filter(id=invoice_id, hospital_id=hospital_id).first()
    if not invoice_ref:
        raise ValidationError({"invoice_id": "Invoice was not found in this hospital."})

    patient_visit_id = invoice_ref.patient_visit_id
    if patient_visit_id:
        _, visit = _lock_visit_and_workflow(hospital_id, patient_visit_id)
        if visit.status == PatientVisit.Status.CANCELLED:
            raise ValidationError({
                "patient_visit_id": "Cannot issue an invoice for a cancelled patient visit."
            })

    is_visit_settled = False
    settled_zero_total = False
    with accounting_rls_context(hospital_id):
        invoice = Invoice.objects.select_for_update().get(id=invoice_id, hospital_id=hospital_id)
        if invoice.status != InvoiceStatus.DRAFT:
            raise ValidationError({"status": f"Only draft invoices can be issued (current: {invoice.status})."})

        if not InvoiceItem.objects.filter(
            hospital_id=hospital_id,
            invoice=invoice,
            status=InvoiceItemStatus.ACTIVE,
        ).exists():
            raise ValidationError({"items": "Cannot issue an invoice with no active line items."})

        recalculate_invoice_totals(invoice)
        invoice.issued_at = timezone.now()
        if invoice.total == Decimal("0.00"):
            invoice.status = InvoiceStatus.PAID
            settled_zero_total = True
        else:
            invoice.status = InvoiceStatus.ISSUED
        invoice.save(update_fields=["status", "issued_at"])

        if settled_zero_total and patient_visit_id:
            is_visit_settled = _is_visit_billing_settled(hospital_id, patient_visit_id)

    if settled_zero_total and patient_visit_id and is_visit_settled:
        from apps.workflow.integrations import on_invoice_settled

        on_invoice_settled(
            hospital_id=hospital_id,
            patient_visit_id=patient_visit_id,
            invoice_id=invoice.id,
            is_visit_settled=is_visit_settled,
            reason="Zero-total invoice settled on issuance.",
        )

    return invoice


@transaction.atomic
def post_consultation_to_invoice(*, consultation_id, invoice_id, department_id) -> InvoiceItem:
    """
    Posts a Consultation charge (Doctor.consultation_fee or Doctor.follow_up_fee)
    to a DRAFT Invoice, preserving historical price and preventing duplicates.
    """
    from apps.clinic.models import Consultation

    if not department_id:
        raise ValidationError({"department_id": "Clinical department_id is required."})

    try:
        consultation = (
            Consultation.objects.select_related("doctor", "patient_visit")
            .get(id=consultation_id)
        )
    except (Consultation.DoesNotExist, DjangoValidationError):
        raise ValidationError({"consultation_id": "Consultation was not found."})

    _, visit = _lock_visit_and_workflow(consultation.hospital_id, consultation.patient_visit_id)
    if visit.status == PatientVisit.Status.CANCELLED:
        raise ValidationError({
            "patient_visit_id": "Cannot post consultation charges for a cancelled patient visit."
        })
    consultation = Consultation.objects.select_for_update().select_related("doctor", "patient_visit").get(
        id=consultation_id
    )
    visit_type = consultation.patient_visit.visit_type
    if visit_type == PatientVisit.VisitType.FOLLOW_UP:
        fee = Decimal(consultation.doctor.follow_up_fee)
        desc = f"Follow-up Consultation - {consultation.doctor.full_name}"
    else:
        fee = Decimal(consultation.doctor.consultation_fee)
        desc = f"Consultation - {consultation.doctor.full_name}"
    cons_patient_id = consultation.patient_visit.patient_id
    cons_visit_id = consultation.patient_visit_id
    cons_appt_id = consultation.appointment_id
    cons_hospital_id = consultation.hospital_id

    with accounting_rls_context(cons_hospital_id):
        try:
            invoice = Invoice.objects.select_for_update().get(id=invoice_id, hospital_id=cons_hospital_id)
        except (Invoice.DoesNotExist, DjangoValidationError):
            raise ValidationError({"invoice_id": "Invoice was not found in this hospital."})

        if invoice.status != InvoiceStatus.DRAFT:
            raise ValidationError({"invoice_id": "Consultation charges can only be posted to a draft invoice."})

        if invoice.patient_visit_id and invoice.patient_visit_id != cons_visit_id:
            raise ValidationError({"patient_visit": "Invoice and Consultation must belong to the same patient visit."})

        if not invoice.patient_id:
            invoice.patient_id = cons_patient_id
        if not invoice.patient_visit_id:
            invoice.patient_visit_id = cons_visit_id
        if invoice.patient_id != cons_patient_id:
            raise ValidationError({"patient": "Invoice and Consultation must belong to the same patient."})
        invoice.save(update_fields=["patient_id", "patient_visit_id"])

        existing_consultation = InvoiceItem.objects.filter(
            hospital_id=cons_hospital_id,
            consultation_id=consultation.id,
            status=InvoiceItemStatus.ACTIVE,
        ).first()
        if existing_consultation:
            raise ValidationError({
                "consultation_id": "A consultation charge has already been posted for this consultation."
            })

        if cons_appt_id:
            existing_appt = InvoiceItem.objects.filter(
                hospital_id=cons_hospital_id,
                appointment_id=cons_appt_id,
                status=InvoiceItemStatus.ACTIVE,
            ).first()
            if existing_appt:
                raise ValidationError({
                    "appointment_id": "A consultation charge has already been posted for this appointment."
                })

        try:
            with transaction.atomic():
                item = InvoiceItem.objects.create(
                    hospital_id=cons_hospital_id,
                    invoice=invoice,
                    department_id=department_id,
                    consultation_id=consultation.id,
                    description=desc,
                    quantity=1,
                    unit_price=fee,
                    line_total=fee,
                    status=InvoiceItemStatus.ACTIVE,
                )
        except IntegrityError:
            raise ValidationError({
                "consultation_id": "A consultation charge has already been posted for this consultation."
            })

        recalculate_invoice_totals(invoice)
        return item


@transaction.atomic
def post_test_order_to_invoice(*, test_order, invoice_id, department_id):
    """
    Posts all non-cancelled TestOrderItems from a Diagnostic TestOrder to an Invoice.
    Enforces global lock order: WorkflowInstance -> PatientVisit -> Invoice -> TestOrderItem.
    Preserves compatibility with attach_test_order_to_invoice() callers.
    """
    from apps.diagnostic.models import TestOrder, TestOrderItem

    if not test_order.patient_id:
        raise ValidationError("The TestOrder must be linked to a patient.")
    if not department_id:
        raise ValidationError("Diagnostic department_id is required for the invoice line.")

    if test_order.patient_visit_id:
        _, visit = _lock_visit_and_workflow(test_order.hospital_id, test_order.patient_visit_id)
        if visit.status == PatientVisit.Status.CANCELLED:
            raise ValidationError({
                "patient_visit_id": "Cannot post diagnostic charges for a cancelled patient visit."
            })

    if test_order.status == TestOrder.Status.CANCELLED:
        raise ValidationError({
            "test_order": "Cannot post charges for a cancelled diagnostic test order."
        })

    # Accounting rows are always read and written under the hms_app role and
    # tenant context. Keep the invoice lock while leaving that role temporarily
    # to lock the non-Accounting source rows below.
    with accounting_rls_context(test_order.hospital_id):
        try:
            invoice = Invoice.objects.select_for_update().get(
                id=invoice_id,
                hospital_id=test_order.hospital_id,
            )
        except (Invoice.DoesNotExist, DjangoValidationError):
            raise ValidationError("Invoice was not found in this hospital.")

        if invoice.status != InvoiceStatus.DRAFT:
            raise ValidationError("Only draft invoices can receive new test items.")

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
        invoice.save(update_fields=["patient_id", "patient_visit_id"])

    # Diagnostic tables are outside Accounting RLS and are not granted to
    # hms_app. The outer atomic transaction retains the invoice lock across the
    # context exit/re-entry. Lock only source rows; the nullable catalog join is
    # used to read the existing description and is not itself locked.
    order_items = list(
        TestOrderItem.objects.select_for_update(of=("self",))
        .select_related("diagnostic_test")
        .filter(
            hospital_id=test_order.hospital_id,
            test_order=test_order,
        )
        .exclude(status=TestOrderItem.Status.CANCELLED)
        .order_by("id")
    )
    if not order_items:
        raise ValidationError("This TestOrder has no billable test items.")

    if any(item.diagnostic_test_id is None or item.price_at_order is None for item in order_items):
        raise ValidationError(
            "Manual diagnostic test items cannot be invoiced without catalog billing support."
        )

    item_specs = [
        (item.id, item.diagnostic_test.name, Decimal(item.price_at_order))
        for item in order_items
    ]

    # Re-enter the tenant role for every InvoiceItem lookup/write and for total
    # recalculation. No Diagnostic ORM query runs in this block.
    with accounting_rls_context(test_order.hospital_id):
        created_items = []
        for oi_id, test_name, price in item_specs:
            existing = InvoiceItem.objects.filter(
                hospital_id=test_order.hospital_id,
                test_order_item_id=oi_id,
                status=InvoiceItemStatus.ACTIVE,
            ).first()
            if existing:
                if existing.invoice_id != invoice.id:
                    raise ValidationError(
                        "A TestOrderItem is already attached to another active invoice."
                    )
                continue

            invoice_item = InvoiceItem.objects.create(
                hospital_id=test_order.hospital_id,
                invoice=invoice,
                department_id=department_id,
                test_order_item_id=oi_id,
                description=test_name,
                quantity=1,
                unit_price=price,
                line_total=price,
                status=InvoiceItemStatus.ACTIVE,
            )
            created_items.append(invoice_item)

        if created_items:
            recalculate_invoice_totals(invoice)

        return invoice, created_items


@transaction.atomic
def post_medicine_sale_to_invoice(*, medicine_sale_id, invoice_id, department_id):
    """
    Posts all MedicineSaleItems from a COMPLETED Pharmacy MedicineSale to a DRAFT Invoice.
    Resolves PatientVisit via Prescription -> Consultation -> PatientVisit.
    Prevents duplicate active charges and preserves existing Pharmacy stock/sale data.
    """
    from apps.pharmacy.models import MedicineSale, MedicineSaleItem

    if not department_id:
        raise ValidationError({"department_id": "Pharmacy department_id is required."})

    try:
        sale_ref = MedicineSale.objects.select_related(
            "prescription",
            "prescription__consultation",
        ).get(id=medicine_sale_id)
    except (MedicineSale.DoesNotExist, DjangoValidationError):
        raise ValidationError({"medicine_sale_id": "MedicineSale was not found."})

    if sale_ref.status != MedicineSale.Status.COMPLETED:
        raise ValidationError({"medicine_sale_id": "Only completed medicine sales can be posted to an invoice."})

    visit_id = (
        sale_ref.prescription.consultation.patient_visit_id
        if sale_ref.prescription_id and sale_ref.prescription.consultation_id
        else None
    )
    if not visit_id:
        raise ValidationError({"medicine_sale_id": "MedicineSale must be linked to a valid patient visit."})

    _, visit = _lock_visit_and_workflow(sale_ref.hospital_id, visit_id)
    if visit.status == PatientVisit.Status.CANCELLED:
        raise ValidationError({
            "patient_visit_id": "Cannot post pharmacy charges for a cancelled patient visit."
        })

    sale = MedicineSale.objects.select_for_update().get(id=medicine_sale_id, hospital_id=sale_ref.hospital_id)
    sale_items = list(
        MedicineSaleItem.objects.select_for_update()
        .select_related("batch__medicine")
        .filter(hospital_id=sale.hospital_id, sale=sale)
        .order_by("id")
    )
    if not sale_items:
        raise ValidationError({"medicine_sale_id": "MedicineSale has no items to post."})

    sale_specs = [
        (
            si.id,
            f"{si.batch.medicine.name} ({sale.sale_number})",
            si.quantity,
            Decimal(si.unit_price),
            Decimal(si.total_price),
        )
        for si in sale_items
    ]
    sale_items_subtotal = sum((spec[4] for spec in sale_specs), Decimal("0.00"))
    sale_discount = Decimal(sale.discount or 0).quantize(Decimal("0.01"))
    if sale_discount < Decimal("0.00"):
        raise ValidationError({"discount": "MedicineSale discount cannot be negative."})
    if sale_discount > sale_items_subtotal:
        raise ValidationError({"discount": "MedicineSale discount cannot exceed sale subtotal."})

    with accounting_rls_context(sale.hospital_id):
        try:
            invoice = Invoice.objects.select_for_update().get(
                id=invoice_id,
                hospital_id=sale.hospital_id,
            )
        except (Invoice.DoesNotExist, DjangoValidationError):
            raise ValidationError({"invoice_id": "Invoice was not found in this hospital."})

        if invoice.status != InvoiceStatus.DRAFT:
            raise ValidationError({"invoice_id": "Pharmacy charges can only be posted to a draft invoice."})

        if sale.patient_id and invoice.patient_id and sale.patient_id != invoice.patient_id:
            raise ValidationError({"patient": "Invoice and MedicineSale must belong to the same patient."})
        if invoice.patient_visit_id and invoice.patient_visit_id != visit_id:
            raise ValidationError({"patient_visit": "Invoice and MedicineSale must belong to the same patient visit."})

        if not invoice.patient_id and sale.patient_id:
            invoice.patient_id = sale.patient_id
        if not invoice.patient_visit_id:
            invoice.patient_visit_id = visit_id
        invoice.save(update_fields=["patient_id", "patient_visit_id"])

        created_items = []
        for si_id, desc, qty, unit_price, total_price in sale_specs:
            existing = InvoiceItem.objects.filter(
                hospital_id=sale.hospital_id,
                medicine_sale_item_id=si_id,
                status=InvoiceItemStatus.ACTIVE,
            ).first()
            if existing:
                raise ValidationError({
                    "medicine_sale_item_id": "A medicine sale item has already been posted to an active invoice."
                })

            try:
                with transaction.atomic():
                    inv_item = InvoiceItem.objects.create(
                        hospital_id=sale.hospital_id,
                        invoice=invoice,
                        department_id=department_id,
                        medicine_sale_item_id=si_id,
                        description=desc,
                        quantity=qty,
                        unit_price=unit_price,
                        line_total=total_price,
                        status=InvoiceItemStatus.ACTIVE,
                    )
            except IntegrityError:
                raise ValidationError({
                    "medicine_sale_item_id": "A medicine sale item has already been posted to an active invoice."
                })
            created_items.append(inv_item)

        if sale_discount > Decimal("0.00"):
            invoice.discount = (Decimal(invoice.discount or 0) + sale_discount).quantize(Decimal("0.01"))
            invoice.save(update_fields=["discount"])

        recalculate_invoice_totals(invoice)

    sale.invoice_id = invoice.id
    sale.save(update_fields=["invoice_id"])
    return invoice, created_items


ALLOWED_EXPENSE_TRANSITIONS = {
    ExpenseStatus.DRAFT: {ExpenseStatus.PENDING_APPROVAL, ExpenseStatus.REJECTED},
    ExpenseStatus.PENDING_APPROVAL: {ExpenseStatus.APPROVED, ExpenseStatus.REJECTED},
    ExpenseStatus.APPROVED: {ExpenseStatus.PAID, ExpenseStatus.REJECTED},
    ExpenseStatus.PAID: set(),
    ExpenseStatus.REJECTED: set(),
}


def create_expense(
    *,
    hospital_id,
    expense_category_id,
    account_id,
    amount,
    expense_date,
    description: str,
    supplier_id=None,
    initial_status: str = ExpenseStatus.DRAFT,
) -> Expense:
    hospital_id = normalize_hospital_uuid(hospital_id)
    if initial_status not in (ExpenseStatus.DRAFT, ExpenseStatus.PENDING_APPROVAL):
        raise ValidationError({"status": "New expenses must start in draft or pending_approval status."})

    amount_dec = _validate_payment_amount(amount)
    cleaned_desc = (description or "").strip()
    if not cleaned_desc:
        raise ValidationError({"description": "Expense description is required."})

    with transaction.atomic():
        with accounting_rls_context(hospital_id):
            category = ExpenseCategory.objects.filter(
                id=expense_category_id, hospital_id=hospital_id
            ).first()
            if not category:
                raise ValidationError({"expense_category_id": "Expense category does not belong to this hospital."})

            account = Account.objects.filter(
                id=account_id, hospital_id=hospital_id
            ).first()
            if not account:
                raise ValidationError({"account_id": "Account does not belong to this hospital."})
            if not account.is_active:
                raise ValidationError({"account_id": "Cannot create an expense against an inactive account."})

            expense = Expense.objects.create(
                hospital_id=hospital_id,
                expense_category=category,
                account=account,
                supplier_id=supplier_id,
                amount=amount_dec,
                expense_date=expense_date,
                description=cleaned_desc,
                status=initial_status,
            )
    return expense


def update_expense(
    *,
    hospital_id,
    expense_id,
    expense_category_id=None,
    account_id=None,
    amount=None,
    expense_date=None,
    description=None,
    supplier_id=...,
) -> Expense:
    hospital_id = normalize_hospital_uuid(hospital_id)
    with transaction.atomic():
        with accounting_rls_context(hospital_id):
            expense = (
                Expense.objects.select_for_update()
                .filter(id=expense_id, hospital_id=hospital_id)
                .first()
            )
            if not expense:
                raise ValidationError({"detail": "Expense not found in this hospital."})
            if expense.status not in (ExpenseStatus.DRAFT, ExpenseStatus.PENDING_APPROVAL):
                raise ValidationError({
                    "status": f"Cannot edit an expense in '{expense.status}' status."
                })

            if expense_category_id is not None:
                category = ExpenseCategory.objects.filter(
                    id=expense_category_id, hospital_id=hospital_id
                ).first()
                if not category:
                    raise ValidationError({"expense_category_id": "Expense category does not belong to this hospital."})
                expense.expense_category = category

            if account_id is not None:
                account = Account.objects.filter(
                    id=account_id, hospital_id=hospital_id
                ).first()
                if not account:
                    raise ValidationError({"account_id": "Account does not belong to this hospital."})
                if not account.is_active:
                    raise ValidationError({"account_id": "Cannot assign an inactive account."})
                expense.account = account

            if amount is not None:
                expense.amount = _validate_payment_amount(amount)
            if expense_date is not None:
                expense.expense_date = expense_date
            if description is not None:
                cleaned_desc = description.strip()
                if not cleaned_desc:
                    raise ValidationError({"description": "Expense description cannot be blank."})
                expense.description = cleaned_desc
            if supplier_id is not ...:
                expense.supplier_id = supplier_id

            expense.save()
    return expense


def transition_expense_status(
    *,
    hospital_id,
    expense_id,
    target_status: str,
    actor_hospital_user_id=None,
) -> Expense:
    hospital_id = normalize_hospital_uuid(hospital_id)
    with transaction.atomic():
        with accounting_rls_context(hospital_id):
            expense = (
                Expense.objects.select_for_update()
                .select_related("account", "expense_category")
                .filter(id=expense_id, hospital_id=hospital_id)
                .first()
            )
            if not expense:
                raise ValidationError({"detail": "Expense not found in this hospital."})

            allowed = ALLOWED_EXPENSE_TRANSITIONS.get(expense.status, set())
            if target_status not in allowed:
                raise ValidationError({
                    "status": f"Cannot transition expense from '{expense.status}' to '{target_status}'."
                })

            if target_status == ExpenseStatus.APPROVED:
                expense.approved_by_hospital_user_id = actor_hospital_user_id

            if target_status == ExpenseStatus.PAID:
                if not expense.account.is_active:
                    raise ValidationError({"account_id": "Cannot mark expense paid using an inactive account."})
                if not Transaction.objects.filter(hospital_id=hospital_id, expense=expense).exists():
                    Transaction.objects.create(
                        hospital_id=hospital_id,
                        account=expense.account,
                        expense_category=expense.expense_category,
                        expense=expense,
                        transaction_type=TransactionType.EXPENSE,
                        amount=expense.amount,
                        transaction_date=expense.expense_date,
                        description=expense.description,
                    )

            expense.status = target_status
            expense.save(update_fields=["status", "approved_by_hospital_user_id"])
    return expense


@transaction.atomic
def record_payment_refund(
    *,
    hospital_id,
    payment_id,
    amount,
    received_by_hospital_user_id,
    idempotency_key,
    method=None,
    paid_at=None,
    reference_no="",
    description="",
) -> tuple[Payment, bool]:
    """
    Records an explicitly confirmed external refund against a COMPLETED original PAYMENT
    using the original payment's Account, creates its append-only REFUND Transaction,
    and updates Invoice settlement atomically.
    Never reopens completed PatientVisits or revokes released Diagnostic reports.
    """
    hospital_id = normalize_hospital_uuid(hospital_id)
    amount_dec = _validate_payment_amount(amount)

    clean_key = str(idempotency_key).strip() if idempotency_key is not None else ""
    if not clean_key:
        raise ValidationError({"idempotency_key": "Idempotency key is required."})
    if len(clean_key) > 160:
        raise ValidationError({"idempotency_key": "Idempotency key must be at most 160 characters."})

    if method is not None and method not in PaymentMethod.values:
        raise ValidationError({"method": f"Invalid refund method '{method}'."})

    if not received_by_hospital_user_id:
        raise ValidationError({"received_by_hospital_user_id": "Actor user ID is required."})
    try:
        actor_uuid = uuid.UUID(str(received_by_hospital_user_id))
    except (ValueError, TypeError, AttributeError):
        raise ValidationError({"received_by_hospital_user_id": "Invalid actor user UUID."})

    effective_paid_at = paid_at or timezone.now()

    with accounting_rls_context(hospital_id):
        orig_ref = Payment.objects.filter(id=payment_id, hospital_id=hospital_id).first()
        if not orig_ref:
            raise ValidationError({"payment_id": "Original payment was not found in this hospital."})

        # Canonical lock order: Invoice -> Account -> Payment (ordered by id)
        invoice = Invoice.objects.select_for_update().get(
            id=orig_ref.invoice_id, hospital_id=hospital_id
        )
        account = Account.objects.select_for_update().get(
            id=orig_ref.account_id, hospital_id=hospital_id
        )
        orig_payment = Payment.objects.select_for_update().get(
            id=payment_id, hospital_id=hospital_id
        )

        effective_method = method or orig_payment.method

        existing = (
            Payment.objects.select_for_update()
            .filter(hospital_id=hospital_id, idempotency_key=clean_key)
            .first()
        )
        if existing is not None:
            if (
                existing.kind != PaymentKind.REFUND
                or str(existing.refunded_payment_id) != str(orig_payment.id)
                or str(existing.account_id) != str(account.id)
                or existing.amount != amount_dec
                or existing.method != effective_method
            ):
                raise ValidationError({
                    "idempotency_key": "Idempotency key already used for a different refund or payment."
                })
            return existing, False

        if orig_payment.kind != PaymentKind.PAYMENT:
            raise ValidationError({"payment_id": "Cannot refund a refund record."})
        if orig_payment.status != PaymentStatus.COMPLETED:
            raise ValidationError({"status": "Only completed payments can be refunded."})
        if invoice.status == InvoiceStatus.VOIDED:
            raise ValidationError({"invoice": "Cannot refund a payment on a voided invoice."})

        refunded_agg = Payment.objects.filter(
            hospital_id=hospital_id,
            refunded_payment=orig_payment,
            kind=PaymentKind.REFUND,
            status=PaymentStatus.COMPLETED,
        ).aggregate(total_refunded=Coalesce(Sum("amount"), Decimal("0.00")))
        already_refunded = refunded_agg["total_refunded"]
        remaining_refundable = orig_payment.amount - already_refunded

        if remaining_refundable <= Decimal("0.00") or amount_dec > remaining_refundable:
            raise ValidationError({
                "amount": f"Refund amount exceeds remaining refundable balance ({remaining_refundable:.2f})."
            })

        try:
            with transaction.atomic():
                refund_payment = Payment.objects.create(
                    hospital_id=hospital_id,
                    invoice=invoice,
                    account=account,
                    received_by_hospital_user_id=actor_uuid,
                    refunded_payment=orig_payment,
                    amount=amount_dec,
                    method=effective_method,
                    kind=PaymentKind.REFUND,
                    status=PaymentStatus.COMPLETED,
                    reference_no=reference_no or "",
                    idempotency_key=clean_key,
                    paid_at=effective_paid_at,
                )
        except IntegrityError:
            existing = Payment.objects.select_for_update().get(
                hospital_id=hospital_id,
                idempotency_key=clean_key,
            )
            if (
                existing.kind != PaymentKind.REFUND
                or str(existing.refunded_payment_id) != str(orig_payment.id)
                or str(existing.account_id) != str(account.id)
                or existing.amount != amount_dec
                or existing.method != effective_method
            ):
                raise ValidationError({
                    "idempotency_key": "Idempotency key already used for a different refund or payment."
                })
            return existing, False

        tx_desc = (description or "").strip() or (
            f"Confirmed refund for payment {orig_payment.id} on invoice {invoice.invoice_number}"
        )
        Transaction.objects.create(
            hospital_id=hospital_id,
            account=account,
            payment=refund_payment,
            transaction_type=TransactionType.REFUND,
            amount=amount_dec,
            transaction_date=effective_paid_at.date(),
            description=tx_desc,
        )

        recalculate_invoice_settlement(invoice)

    return refund_payment, True


@transaction.atomic
def void_invoice(
    *,
    hospital_id,
    invoice_id,
    void_reason: str,
    voided_by_hospital_user_id,
) -> Invoice:
    """
    Voids a DRAFT or ISSUED invoice with zero amount_paid and no completed payments.
    Marks ACTIVE InvoiceItems as VOIDED so operational sources can be re-billed if needed,
    preserving all historical financial records.
    """
    hospital_id = normalize_hospital_uuid(hospital_id)
    cleaned_reason = (void_reason or "").strip()
    if not cleaned_reason:
        raise ValidationError({"void_reason": "A void reason is required."})

    if not voided_by_hospital_user_id:
        raise ValidationError({"voided_by_hospital_user_id": "Actor user ID is required."})
    try:
        actor_uuid = uuid.UUID(str(voided_by_hospital_user_id))
    except (ValueError, TypeError, AttributeError):
        raise ValidationError({"voided_by_hospital_user_id": "Invalid actor user UUID."})

    with accounting_rls_context(hospital_id):
        invoice_ref = Invoice.objects.filter(id=invoice_id, hospital_id=hospital_id).first()
    if not invoice_ref:
        raise ValidationError({"invoice_id": "Invoice was not found in this hospital."})

    patient_visit_id = invoice_ref.patient_visit_id
    if patient_visit_id:
        _lock_visit_and_workflow(hospital_id, patient_visit_id)

    with accounting_rls_context(hospital_id):
        invoice = (
            Invoice.objects.select_for_update()
            .filter(id=invoice_id, hospital_id=hospital_id)
            .first()
        )
        if not invoice:
            raise ValidationError({"invoice_id": "Invoice was not found in this hospital."})
        if invoice.status == InvoiceStatus.VOIDED:
            raise ValidationError({"status": "Invoice is already voided."})
        if invoice.status not in (InvoiceStatus.DRAFT, InvoiceStatus.ISSUED):
            raise ValidationError({
                "status": f"Cannot void an invoice with status '{invoice.status}'. Only draft or issued unpaid invoices can be voided."
            })

        has_completed_payment = Payment.objects.filter(
            hospital_id=hospital_id,
            invoice=invoice,
            kind=PaymentKind.PAYMENT,
            status=PaymentStatus.COMPLETED,
        ).exists()
        if has_completed_payment or invoice.amount_paid != Decimal("0.00"):
            raise ValidationError({
                "status": "Cannot void an invoice with recorded payments."
            })

        InvoiceItem.objects.filter(
            hospital_id=hospital_id,
            invoice=invoice,
            status=InvoiceItemStatus.ACTIVE,
        ).update(status=InvoiceItemStatus.VOIDED)

        invoice.status = InvoiceStatus.VOIDED
        invoice.void_reason = cleaned_reason
        invoice.voided_by_hospital_user_id = actor_uuid
        invoice.voided_at = timezone.now()
        invoice.save(update_fields=["status", "void_reason", "voided_by_hospital_user_id", "voided_at"])

        is_visit_settled = (
            _is_visit_billing_settled(hospital_id, patient_visit_id)
            if patient_visit_id
            else False
        )

    if patient_visit_id and is_visit_settled:
        from apps.workflow.integrations import on_invoice_voided

        on_invoice_voided(
            hospital_id=hospital_id,
            patient_visit_id=patient_visit_id,
            invoice_id=invoice.id,
            is_visit_settled=is_visit_settled,
            reason=cleaned_reason,
        )

    return invoice
