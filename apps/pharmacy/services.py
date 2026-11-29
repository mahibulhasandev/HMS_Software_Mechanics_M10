
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from uuid import uuid4

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from rest_framework.exceptions import ValidationError

from .models import (
    Medicine,
    MedicineBatch,
    Purchase,
    PurchaseItem,
    MedicineSale,
    MedicineSaleItem,
    StockTransaction,
)


TWO_PLACES = Decimal("0.01")


# =====================================================
# COMMON HELPER FUNCTIONS
# =====================================================

def money(value):
    return Decimal(str(value)).quantize(
        TWO_PLACES,
        rounding=ROUND_HALF_UP,
    )


def validate_decimal(value, field_name):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError({
            field_name: "Enter a valid number."
        })

    if not result.is_finite() or result < 0:
        raise ValidationError({
            field_name: "Value must be a non-negative number."
        })

    return money(result)


def validate_positive_integer(value, field_name):
    try:
        result = int(value)
    except (TypeError, ValueError, OverflowError):
        raise ValidationError({
            field_name: "Enter a valid whole number."
        })

    if isinstance(value, bool) or str(result) != str(value) or result <= 0:
        raise ValidationError({
            field_name: "Quantity must be a positive whole number."
        })

    return result


# =====================================================
# PURCHASE RECEIVE SERVICE
# =====================================================

@transaction.atomic
def receive_purchase_order(purchase_id):

    try:
        purchase = (
            Purchase.objects
            .select_for_update()
            .select_related("supplier", "hospital")
            .get(id=purchase_id)
        )
    except Purchase.DoesNotExist:
        raise ValidationError({
            "purchase": "Purchase not found."
        })

    if purchase.status != Purchase.Status.DRAFT:
        raise ValidationError({
            "status": "Only draft purchases can be received."
        })

    if purchase.supplier.hospital_id != purchase.hospital_id:
        raise ValidationError({
            "supplier": "Supplier belongs to another hospital."
        })

    purchase_items = list(
        PurchaseItem.objects
        .select_for_update()
        .select_related("medicine")
        .filter(purchase=purchase)
        .order_by("id")
    )

    if not purchase_items:
        raise ValidationError({
            "items": "This purchase has no items."
        })

    today = timezone.localdate()
    subtotal = Decimal("0.00")

    for item in purchase_items:

        if item.hospital_id != purchase.hospital_id:
            raise ValidationError({
                "hospital": "Purchase item hospital does not match."
            })

        if item.medicine.hospital_id != purchase.hospital_id:
            raise ValidationError({
                "medicine": "Medicine belongs to another hospital."
            })

        quantity = validate_positive_integer(
            item.quantity,
            "quantity",
        )

        unit_price = validate_decimal(
            item.unit_price,
            "unit_price",
        )

        if not item.batch_number:
            raise ValidationError({
                "batch_number": "Batch number is required."
            })

        if not item.expiry_date:
            raise ValidationError({
                "expiry_date": "Expiry date is required."
            })

        if item.expiry_date <= today:
            raise ValidationError({
                "expiry_date": "Expired medicines cannot be received."
            })

        if (
            item.manufacturing_date
            and item.manufacturing_date > item.expiry_date
        ):
            raise ValidationError({
                "manufacturing_date": (
                    "Manufacturing date cannot be after expiry date."
                )
            })

        item_total = money(Decimal(quantity) * unit_price)

        item.total_price = item_total
        item.save(update_fields=["total_price"])

        subtotal += item_total

        # Find existing batch or create a new batch.
        batch = (
            MedicineBatch.objects
            .select_for_update()
            .filter(
                hospital_id=purchase.hospital_id,
                medicine_id=item.medicine_id,
                batch_number=item.batch_number,
            )
            .first()
        )

        if batch:

            if batch.expiry_date != item.expiry_date:
                raise ValidationError({
                    "batch_number": (
                        "Existing batch has a different expiry date."
                    )
                })

            if batch.manufacturing_date != item.manufacturing_date:
                raise ValidationError({
                    "batch_number": (
                        "Existing batch has a different manufacturing date."
                    )
                })

            if money(batch.purchase_price) != unit_price:
                raise ValidationError({
                    "batch_number": (
                        "Existing batch has a different purchase price."
                    )
                })

            batch.quantity_received += quantity
            batch.quantity_available += quantity

            batch.save(update_fields=[
                "quantity_received",
                "quantity_available",
            ])

        else:
            batch = MedicineBatch.objects.create(
                hospital_id=purchase.hospital_id,
                medicine=item.medicine,
                supplier=purchase.supplier,
                batch_number=item.batch_number,
                manufacturing_date=item.manufacturing_date,
                expiry_date=item.expiry_date,
                quantity_received=quantity,
                quantity_available=quantity,
                purchase_price=unit_price,
                selling_price=item.medicine.selling_price,
            )

        # Record stock transaction.
        StockTransaction.objects.create(
            hospital_id=purchase.hospital_id,
            batch=batch,
            transaction_type=StockTransaction.TransactionType.PURCHASE,
            quantity_change=quantity,
            reference_number=purchase.purchase_number,
            notes="Stock added from purchase.",
        )

    discount = validate_decimal(
        purchase.discount,
        "discount",
    )

    subtotal = money(subtotal)

    if discount > subtotal:
        raise ValidationError({
            "discount": "Discount cannot exceed subtotal."
        })

    purchase.subtotal = subtotal
    purchase.discount = discount
    purchase.total_amount = money(subtotal - discount)
    purchase.status = Purchase.Status.RECEIVED

    purchase.save(update_fields=[
        "subtotal",
        "discount",
        "total_amount",
        "status",
    ])

    return purchase


# =====================================================
# MEDICINE SALE SERVICE
# =====================================================

@transaction.atomic
def create_sale(
    hospital,
    items,
    patient=None,
    prescription=None,
    notes="",
):

    if not hospital or not hospital.pk:
        raise ValidationError({
            "hospital": "A valid hospital is required."
        })

    if not items:
        raise ValidationError({
            "items": "At least one medicine is required."
        })

    if patient and patient.hospital_id != hospital.id:
        raise ValidationError({
            "patient": "Patient belongs to another hospital."
        })

    if prescription and prescription.hospital_id != hospital.id:
        raise ValidationError({
            "prescription": "Prescription belongs to another hospital."
        })

    sale = MedicineSale.objects.create(
        hospital=hospital,
        patient=patient,
        prescription=prescription,
        sale_number=f"SALE-{uuid4().hex[:12].upper()}",
        sale_date=timezone.now(),
        subtotal=Decimal("0.00"),
        discount=Decimal("0.00"),
        total_amount=Decimal("0.00"),
        status=MedicineSale.Status.DRAFT,
        notes=notes,
    )

    sale_subtotal = Decimal("0.00")
    sale_discount = Decimal("0.00")

    for line_number, item_data in enumerate(items, start=1):

        medicine_id = item_data.get("medicine_id")

        if not medicine_id:
            raise ValidationError({
                "medicine_id": (
                    f"Medicine ID is required for item {line_number}."
                )
            })

        try:
            medicine = Medicine.objects.get(
                id=medicine_id,
                hospital=hospital,
                is_active=True,
            )
        except Medicine.DoesNotExist:
            raise ValidationError({
                "medicine_id": (
                    f"Active medicine not found for item {line_number}."
                )
            })

        quantity = validate_positive_integer(
            item_data.get("quantity"),
            "quantity",
        )

        requested_discount = validate_decimal(
            item_data.get("discount", 0),
            "discount",
        )

        # FEFO: First Expiry, First Out.
        batches = list(
            MedicineBatch.objects
            .select_for_update()
            .filter(
                hospital=hospital,
                medicine=medicine,
                quantity_available__gt=0,
                expiry_date__gt=timezone.localdate(),
            )
            .order_by("expiry_date", "id")
        )

        available_quantity = sum(
            batch.quantity_available for batch in batches
        )

        if available_quantity < quantity:
            raise ValidationError({
                "stock": (
                    f"Insufficient stock for {medicine.name}. "
                    f"Available: {available_quantity}, "
                    f"Requested: {quantity}."
                )
            })

        allocations = []
        remaining_quantity = quantity
        line_subtotal = Decimal("0.00")

        # Allocate stock from earliest-expiry batches.
        for batch in batches:

            if remaining_quantity <= 0:
                break

            allocated_quantity = min(
                batch.quantity_available,
                remaining_quantity,
            )

            batch_price = money(batch.selling_price)

            gross_amount = money(
                Decimal(allocated_quantity) * batch_price
            )

            allocations.append({
                "batch": batch,
                "quantity": allocated_quantity,
                "unit_price": batch_price,
                "gross_amount": gross_amount,
            })

            line_subtotal += gross_amount
            remaining_quantity -= allocated_quantity

        line_subtotal = money(line_subtotal)

        if requested_discount > line_subtotal:
            raise ValidationError({
                "discount": (
                    f"Discount cannot exceed the price of {medicine.name}."
                )
            })

        # Allocate discount proportionally across batches.
        allocated_discount = Decimal("0.00")

        for index, allocation in enumerate(allocations):

            if index == len(allocations) - 1:
                batch_discount = money(
                    requested_discount - allocated_discount
                )

            elif line_subtotal == 0:
                batch_discount = Decimal("0.00")

            else:
                batch_discount = money(
                    requested_discount
                    * allocation["gross_amount"]
                    / line_subtotal
                )

            if (
                batch_discount > allocation["gross_amount"]
                or batch_discount < 0
            ):
                raise ValidationError({
                    "discount": "Invalid discount allocation."
                })

            allocated_discount += batch_discount

            batch = allocation["batch"]
            allocated_quantity = allocation["quantity"]

            # Deduct stock safely.
            batch.quantity_available = (
                F("quantity_available") - allocated_quantity
            )

            batch.save(update_fields=["quantity_available"])
            batch.refresh_from_db()

            item_total = money(
                allocation["gross_amount"] - batch_discount
            )

            MedicineSaleItem.objects.create(
                hospital=hospital,
                sale=sale,
                batch=batch,
                quantity=allocated_quantity,
                unit_price=allocation["unit_price"],
                discount=batch_discount,
                total_price=item_total,
            )

            # Record stock-out transaction.
            StockTransaction.objects.create(
                hospital=hospital,
                batch=batch,
                transaction_type=StockTransaction.TransactionType.SALE,
                quantity_change=-allocated_quantity,
                reference_number=sale.sale_number,
                notes="Stock deducted from medicine sale.",
            )

        sale_subtotal += line_subtotal
        sale_discount += requested_discount

    sale.subtotal = money(sale_subtotal)
    sale.discount = money(sale_discount)
    sale.total_amount = money(
        sale_subtotal - sale_discount
    )
    sale.status = MedicineSale.Status.COMPLETED

    sale.save(update_fields=[
        "subtotal",
        "discount",
        "total_amount",
        "status",
    ])

    return sale
