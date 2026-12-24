from decimal import Decimal
import uuid
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied

from apps.pharmacy.models import (
    MedicineBatch,
    MedicineSale,
    MedicineSaleItem,
    StockTransaction,
)
from apps.clinic.models import Prescription, PrescriptionItem


def get_prescription_dispensing_summary(prescription):
    """
    Computes dispensing summary for a Prescription and its PrescriptionItems:
    Returns dict:
      - status: 'pending' (no items dispensed), 'partially_dispensed', 'fully_dispensed'
      - items_summary: dict mapping prescription_item_id -> {
            prescribed_quantity,
            dispensed_quantity,
            remaining_quantity,
            is_fully_dispensed
        }
    """
    items = prescription.items.all()
    # Query dispensed quantities per prescription_item for completed sales
    dispensed_quantities = dict(
        MedicineSaleItem.objects.filter(
            prescription_item__in=items,
            sale__status=MedicineSale.Status.COMPLETED,
        )
        .values("prescription_item_id")
        .annotate(total_dispensed=Sum("quantity"))
        .values_list("prescription_item_id", "total_dispensed")
    )

    items_summary = {}
    all_dispensed = True
    any_dispensed = False

    for item in items:
        dispensed_qty = dispensed_quantities.get(item.id, 0)
        prescribed_qty = item.quantity
        remaining_qty = max(0, prescribed_qty - dispensed_qty)
        is_done = (dispensed_qty >= prescribed_qty)

        if dispensed_qty > 0:
            any_dispensed = True
        if not is_done:
            all_dispensed = False

        items_summary[str(item.id)] = {
            "prescription_item_id": str(item.id),
            "medicine_id": str(item.medicine_id) if item.medicine_id else None,
            "prescribed_quantity": prescribed_qty,
            "dispensed_quantity": dispensed_qty,
            "remaining_quantity": remaining_qty,
            "is_fully_dispensed": is_done,
        }

    if not items:
        status_label = "no_items"
    elif all_dispensed:
        status_label = "fully_dispensed"
    elif any_dispensed:
        status_label = "partially_dispensed"
    else:
        status_label = "pending"

    return {
        "status": status_label,
        "items": list(items_summary.values()),
        "items_by_id": items_summary,
    }


@transaction.atomic
def receive_medicine_batch(
    *,
    hospital_id,
    medicine,
    batch_number: str,
    expiry_date,
    quantity_received: int,
    purchase_price: Decimal,
    selling_price: Decimal,
    supplier=None,
    manufacturing_date=None,
    quantity_available=None,
) -> MedicineBatch:
    """
    Atomically receives a new MedicineBatch and records the corresponding
    PURCHASE StockTransaction ledger entry inside a single transaction.
    If either write fails, both roll back.
    """
    if not hospital_id:
        raise ValidationError({"hospital": "Hospital context is required."})
    if not medicine or str(medicine.hospital_id) != str(hospital_id):
        raise ValidationError({"medicine": "Selected medicine must belong to the active hospital."})
    if supplier and str(supplier.hospital_id) != str(hospital_id):
        raise ValidationError({"supplier": "Selected supplier must belong to the active hospital."})
    if quantity_received is None or int(quantity_received) <= 0:
        raise ValidationError({"quantity_received": "Received quantity must be greater than zero."})

    qty_received = int(quantity_received)
    qty_available = qty_received if quantity_available is None else int(quantity_available)
    if qty_available != qty_received:
        raise ValidationError({
            "quantity_available": "Initial available quantity must equal received quantity."
        })
    if purchase_price is None or Decimal(purchase_price) < Decimal("0.00"):
        raise ValidationError({"purchase_price": "Purchase price cannot be negative."})
    if selling_price is None or Decimal(selling_price) < Decimal("0.00"):
        raise ValidationError({"selling_price": "Selling price cannot be negative."})
    if manufacturing_date and expiry_date and manufacturing_date > expiry_date:
        raise ValidationError({"expiry_date": "Expiry date cannot be earlier than manufacturing date."})

    batch = MedicineBatch(
        hospital_id=hospital_id,
        medicine=medicine,
        supplier=supplier,
        batch_number=batch_number.strip(),
        manufacturing_date=manufacturing_date,
        expiry_date=expiry_date,
        quantity_received=qty_received,
        quantity_available=qty_available,
        purchase_price=purchase_price,
        selling_price=selling_price,
    )
    try:
        batch.full_clean()
        batch.save()
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
        raise ValidationError(detail)
    except IntegrityError:
        raise ValidationError({
            "batch_number": "A batch with this batch number already exists for this medicine."
        })

    StockTransaction.objects.create(
        hospital_id=hospital_id,
        batch=batch,
        transaction_type=StockTransaction.TransactionType.PURCHASE,
        quantity_change=qty_received,
        reference_number=f"BATCH-{batch.batch_number}",
        notes=f"Stock received for {medicine.name} (Batch {batch.batch_number})",
    )
    return batch


@transaction.atomic
def dispense_prescription(
    prescription_id,
    hospital_id,
    items_data,
    discount=Decimal("0.00"),
    notes="",
    sale_number=None,
    invoice_id=None,
):
    """
    Dispenses medicines for a given prescription atomically:
    1. Validates prescription exists and matches hospital_id.
    2. Validates prescription belongs to a completed consultation.
    3. Validates patient matching.
    4. Acquires row locks (select_for_update) on MedicineBatch records to guarantee stock integrity.
    5. Checks stock availability across batches.
    6. Ensures requested quantity does not exceed remaining prescribed quantity for any item (preventing over-dispensing / duplicate dispensing).
    7. Creates MedicineSale (status=COMPLETED).
    8. Creates MedicineSaleItems.
    9. Creates StockTransaction records (transaction_type=SALE, negative quantity_change).
    10. Deducts quantity_available from MedicineBatch records.
    Returns the created MedicineSale instance.
    """
    try:
        prescription = Prescription.objects.select_related(
            "consultation",
            "consultation__patient_visit",
            "consultation__patient_visit__patient",
        ).get(id=prescription_id)
    except Prescription.DoesNotExist:
        raise ValidationError({"prescription_id": "Prescription not found."})

    # Tenant check
    if str(prescription.hospital_id) != str(hospital_id):
        raise PermissionDenied("Prescription does not belong to the authorized hospital.")

    # Check consultation is completed
    if not prescription.is_completed:
        raise ValidationError(
            {"prescription_id": "Cannot dispense medicines for an uncompleted consultation."}
        )

    # Global lock order: WorkflowInstance -> PatientVisit -> MedicineBatch -> WorkflowTask
    visit_id = (
        prescription.consultation.patient_visit_id
        if prescription.consultation_id
        else None
    )
    if visit_id:
        from apps.patients.models import PatientVisit
        from apps.workflow.models import WorkflowInstance

        WorkflowInstance.objects.select_for_update().filter(patient_visit_id=visit_id).first()
        PatientVisit.objects.select_for_update().get(pk=visit_id)

    patient = prescription.patient
    if not patient:
        raise ValidationError(
            {"prescription_id": "Prescription does not have an associated patient."}
        )

    if invoice_id is not None:
        from apps.accounting.models import Invoice, InvoiceStatus
        from apps.accounting.rls import accounting_rls_context

        with accounting_rls_context(hospital_id):
            linked_invoice = Invoice.objects.filter(
                id=invoice_id,
                hospital_id=hospital_id,
            ).first()
        if linked_invoice is None:
            raise ValidationError({"invoice_id": "Invoice not found in this hospital."})
        if linked_invoice.status == InvoiceStatus.VOIDED:
            raise ValidationError({"invoice_id": "Cannot link dispensing to a voided invoice."})
        if linked_invoice.patient_id and linked_invoice.patient_id != patient.id:
            raise ValidationError({"invoice_id": "Invoice does not belong to this patient."})
        if visit_id and linked_invoice.patient_visit_id and linked_invoice.patient_visit_id != visit_id:
            raise ValidationError({"invoice_id": "Invoice does not belong to this patient visit."})

    if not items_data:
        raise ValidationError({"items": "At least one item must be provided for dispensing."})

    # Current dispensing summary to prevent over/duplicate dispensing
    summary = get_prescription_dispensing_summary(prescription)
    items_by_id = summary["items_by_id"]

    # Manual prescriptions have no inventory identity. Reject them before creating
    # any sale, sale item, stock transaction, or stock mutation.
    p_items_map = {str(item.id): item for item in prescription.items.all()}

    sale_items_to_create = []
    stock_txs_to_create = []
    subtotal = Decimal("0.00")

    # Aggregate requested quantities per prescription_item to check against remaining
    item_requested_totals = {}
    for entry in items_data:
        p_item_id = str(entry.get("prescription_item_id"))
        qty = int(entry.get("quantity", 0))
        if qty <= 0:
            raise ValidationError({"items": f"Dispense quantity must be positive for item {p_item_id}."})
        item_requested_totals[p_item_id] = item_requested_totals.get(p_item_id, 0) + qty

    for p_item_id, req_qty in item_requested_totals.items():
        if p_item_id not in items_by_id:
            raise ValidationError(
                {"items": f"Prescription item '{p_item_id}' does not belong to this prescription."}
            )
        if p_items_map[p_item_id].medicine_id is None:
            raise ValidationError(
                {
                    "items": (
                        f"Prescription item '{p_item_id}' is a manual medicine and cannot be "
                        "dispensed until a manual medicine inventory policy is defined."
                    )
                }
            )
        remaining = items_by_id[p_item_id]["remaining_quantity"]
        if remaining <= 0:
            raise ValidationError(
                {"items": f"Prescription item '{p_item_id}' has already been fully dispensed."}
            )
        if req_qty > remaining:
            raise ValidationError(
                {
                    "items": (
                        f"Requested quantity ({req_qty}) exceeds remaining prescribed quantity "
                        f"({remaining}) for item '{p_item_id}'."
                    )
                }
            )

    # Manual-item and prescription-quantity validation completes before we lock
    # inventory batches, and all validation still precedes any sale or stock write.
    # Generate sale number if not provided
    if not sale_number:
        sale_number = f"SALE-{timezone.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"

    batch_ids = sorted({str(item["batch_id"]) for item in items_data})
    batches = {
        str(b.id): b
        for b in MedicineBatch.objects.select_for_update()
        .filter(id__in=batch_ids, hospital_id=hospital_id)
        .order_by("id")
    }
    for b_id in batch_ids:
        if b_id not in batches:
            raise ValidationError(
                {"items": f"MedicineBatch '{b_id}' not found or belongs to another hospital."}
            )

    requested_by_batch = {}
    for entry in items_data:
        b_id = str(entry["batch_id"])
        requested_by_batch[b_id] = requested_by_batch.get(b_id, 0) + int(entry["quantity"])

    for b_id, total_requested in requested_by_batch.items():
        batch = batches[b_id]
        if batch.quantity_available < total_requested:
            raise ValidationError(
                {
                    "items": (
                        f"Insufficient stock in batch '{batch.batch_number}' for medicine '{batch.medicine.name}'. "
                        f"Available: {batch.quantity_available}, Requested: {total_requested}."
                    )
                }
            )

    # Validate batches match the prescribed medicine and have sufficient quantity
    for entry in items_data:
        p_item_id = str(entry["prescription_item_id"])
        b_id = str(entry["batch_id"])
        qty = int(entry["quantity"])
        p_item = p_items_map[p_item_id]
        batch = batches[b_id]

        # Catalog prescriptions must match the batch's catalog medicine.
        if str(batch.medicine_id) != str(p_item.medicine_id):
            raise ValidationError(
                {
                    "items": (
                        f"Batch '{batch.batch_number}' medicine ({batch.medicine.name}) does not match "
                        f"prescribed medicine."
                    )
                }
            )

        # Check batch expiry
        if batch.expiry_date < timezone.now().date():
            raise ValidationError(
                {"items": f"Batch '{batch.batch_number}' is expired ({batch.expiry_date})."}
            )

        # Check stock availability
        if batch.quantity_available < qty:
            raise ValidationError(
                {
                    "items": (
                        f"Insufficient stock in batch '{batch.batch_number}' for medicine '{batch.medicine.name}'. "
                        f"Available: {batch.quantity_available}, Requested: {qty}."
                    )
                }
            )

        # Calculate pricing
        unit_price = entry.get("unit_price")
        if unit_price is None:
            unit_price = batch.selling_price
        else:
            unit_price = Decimal(str(unit_price))

        item_discount = Decimal(str(entry.get("discount", "0.00")))
        line_total = (unit_price * qty) - item_discount
        if line_total < 0:
            line_total = Decimal("0.00")

        subtotal += line_total

        sale_items_to_create.append(
            {
                "batch": batch,
                "prescription_item": p_item,
                "quantity": qty,
                "unit_price": unit_price,
                "discount": item_discount,
                "total_price": line_total,
            }
        )

    discount = Decimal(str(discount))
    total_amount = max(Decimal("0.00"), subtotal - discount)

    # Create MedicineSale
    sale = MedicineSale.objects.create(
        hospital_id=hospital_id,
        patient=patient,
        prescription=prescription,
        invoice_id=invoice_id,
        sale_number=sale_number,
        sale_date=timezone.now(),
        subtotal=subtotal,
        discount=discount,
        total_amount=total_amount,
        status=MedicineSale.Status.COMPLETED,
        notes=notes,
    )

    # Save items and deduct stock
    for item_info in sale_items_to_create:
        batch = item_info["batch"]
        qty = item_info["quantity"]

        MedicineSaleItem.objects.create(
            hospital_id=hospital_id,
            sale=sale,
            batch=batch,
            prescription_item=item_info["prescription_item"],
            quantity=qty,
            unit_price=item_info["unit_price"],
            discount=item_info["discount"],
            total_price=item_info["total_price"],
        )

        # Stock deduction
        batch.quantity_available -= qty
        batch.save(update_fields=["quantity_available"])

        # Stock transaction audit entry
        StockTransaction.objects.create(
            hospital_id=hospital_id,
            batch=batch,
            transaction_type=StockTransaction.TransactionType.SALE,
            quantity_change=-qty,
            reference_number=sale.sale_number,
            notes=f"Dispensed for prescription {prescription.id}",
        )

    from apps.workflow.integrations import on_pharmacy_dispensed

    post_summary = get_prescription_dispensing_summary(prescription)
    on_pharmacy_dispensed(sale, prescription, post_summary["status"])

    return sale
