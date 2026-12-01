from decimal import Decimal
import uuid

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounting.models import (
    Invoice,
    InvoiceItem,
    InvoiceItemStatus,
    InvoiceStatus,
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
        _lock_visit_and_workflow(hospital_id, invoice_ref.patient_visit_id)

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
    Transitions a DRAFT invoice to ISSUED after recalculating totals.
    """
    hospital_id = normalize_hospital_uuid(hospital_id)
    with accounting_rls_context(hospital_id):
        invoice_ref = Invoice.objects.filter(id=invoice_id, hospital_id=hospital_id).first()
    if not invoice_ref:
        raise ValidationError({"invoice_id": "Invoice was not found in this hospital."})

    if invoice_ref.patient_visit_id:
        _lock_visit_and_workflow(hospital_id, invoice_ref.patient_visit_id)

    with accounting_rls_context(hospital_id):
        invoice = Invoice.objects.select_for_update().get(id=invoice_id, hospital_id=hospital_id)
        if invoice.status != InvoiceStatus.DRAFT:
            raise ValidationError({"status": f"Only draft invoices can be issued (current: {invoice.status})."})

        recalculate_invoice_totals(invoice)
        invoice.status = InvoiceStatus.ISSUED
        invoice.issued_at = timezone.now()
        invoice.save(update_fields=["status", "issued_at"])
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

    _lock_visit_and_workflow(consultation.hospital_id, consultation.patient_visit_id)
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
    from apps.diagnostic.models import TestOrderItem

    if not test_order.patient_id:
        raise ValidationError("The TestOrder must be linked to a patient.")
    if not department_id:
        raise ValidationError("Diagnostic department_id is required for the invoice line.")

    if test_order.patient_visit_id:
        _lock_visit_and_workflow(test_order.hospital_id, test_order.patient_visit_id)

    order_items = list(
        TestOrderItem.objects.select_for_update()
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

    item_specs = [
        (oi.id, oi.diagnostic_test.name, Decimal(oi.price_at_order))
        for oi in order_items
    ]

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

    _lock_visit_and_workflow(sale_ref.hospital_id, visit_id)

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

        recalculate_invoice_totals(invoice)

    sale.invoice_id = invoice.id
    sale.save(update_fields=["invoice_id"])
    return invoice, created_items
