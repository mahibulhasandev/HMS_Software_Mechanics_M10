
from rest_framework import serializers

from .models import MedicineCategory, Medicine, Supplier
from django.db import transaction
from .models import StockTransaction
from decimal import Decimal
from .models import MedicineSaleReturn, MedicineSaleReturnItem
from django.db.models import Sum

from .models import (
    MedicineCategory,
    Medicine,
    Manufacturer,
    Supplier,
    Purchase,
    PurchaseItem,
    MedicineBatch,
    MedicineSale,
    MedicineSaleItem,
)
class MedicineCategorySerializer(serializers.ModelSerializer):

    class Meta:
        model = MedicineCategory
        fields = [
            "id",
            "hospital",
            "name",
            "description",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        if self.instance and "hospital" in attrs:
            if attrs["hospital"].id != self.instance.hospital_id:
                raise serializers.ValidationError({
                    "hospital": "Hospital cannot be changed."
                })

        return attrs


class MedicineSerializer(serializers.ModelSerializer):

    class Meta:
        model = Medicine
        fields = [
            "id",
            "hospital",
            "category",
            "manufacturer",
            "medicine_code",
            "name",
            "generic_name",
            "medicine_type",
            "strength",
            "unit",
            "purchase_price",
            "selling_price",
            "reorder_level",
            "description",
            "is_active",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        hospital = attrs.get(
            "hospital",
            self.instance.hospital if self.instance else None,
        )

        if self.instance and "hospital" in attrs:
            if attrs["hospital"].id != self.instance.hospital_id:
                raise serializers.ValidationError({
                    "hospital": "Hospital cannot be changed."
                })

        category = attrs.get(
            "category",
            self.instance.category if self.instance else None,
        )

        manufacturer = attrs.get(
            "manufacturer",
            self.instance.manufacturer if self.instance else None,
        )

        if category and hospital and category.hospital_id != hospital.id:
            raise serializers.ValidationError({
                "category": "Category must belong to the selected hospital."
            })

        if manufacturer and hospital:
            if manufacturer.hospital_id != hospital.id:
                raise serializers.ValidationError({
                    "manufacturer": (
                        "Manufacturer must belong to the selected hospital."
                    )
                })

        return attrs
class ManufacturerSerializer(serializers.ModelSerializer):

    class Meta:
        model = Manufacturer
        fields = [
            "id",
            "hospital",
            "name",
            "country",
            "contact_number",
            "email",
            "address",
            "is_active",
            "created_at",
        ]

        read_only_fields = [
            "id",
            "created_at",
        ]

    def validate(self, attrs):
        if self.instance and "hospital" in attrs:
            if attrs["hospital"].id != self.instance.hospital_id:
                raise serializers.ValidationError({
                    "hospital": "Hospital cannot be changed."
                })

        return attrs

class SupplierSerializer(serializers.ModelSerializer):

    class Meta:
        model = Supplier
        fields = [
            "id",
            "hospital",
            "name",
            "contact_person",
            "phone",
            "email",
            "address",
            "is_active",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        if self.instance and "hospital" in attrs:
            if attrs["hospital"].id != self.instance.hospital_id:
                raise serializers.ValidationError({
                    "hospital": "Hospital cannot be changed."
                })

        return attrs

from django.utils import timezone


class MedicineBatchSerializer(serializers.ModelSerializer):

    class Meta:
        model = MedicineBatch
        fields = [
            "id",
            "hospital",
            "medicine",
            "supplier",
            "batch_number",
            "manufacturing_date",
            "expiry_date",
            "quantity_received",
            "quantity_available",
            "purchase_price",
            "selling_price",
            "created_at",
        ]

        read_only_fields = [
            "id",
            "quantity_received",
            "quantity_available",
            "created_at",
        ]

    def validate(self, attrs):
        hospital = attrs.get(
            "hospital",
            self.instance.hospital if self.instance else None,
        )

        medicine = attrs.get(
            "medicine",
            self.instance.medicine if self.instance else None,
        )

        supplier = attrs.get(
            "supplier",
            self.instance.supplier if self.instance else None,
        )

        if self.instance and "hospital" in attrs:
            if attrs["hospital"].id != self.instance.hospital_id:
                raise serializers.ValidationError({
                    "hospital": "Hospital cannot be changed."
                })

        if medicine and hospital:
            if medicine.hospital_id != hospital.id:
                raise serializers.ValidationError({
                    "medicine": "Medicine belongs to another hospital."
                })

        if supplier and hospital:
            if supplier.hospital_id != hospital.id:
                raise serializers.ValidationError({
                    "supplier": "Supplier belongs to another hospital."
                })

        manufacturing_date = attrs.get(
            "manufacturing_date",
            self.instance.manufacturing_date if self.instance else None,
        )

        expiry_date = attrs.get(
            "expiry_date",
            self.instance.expiry_date if self.instance else None,
        )

        if manufacturing_date and expiry_date:
            if manufacturing_date > expiry_date:
                raise serializers.ValidationError({
                    "manufacturing_date": (
                        "Manufacturing date cannot be after expiry date."
                    )
                })

        purchase_price = attrs.get("purchase_price")
        selling_price = attrs.get("selling_price")

        if purchase_price is not None and purchase_price < 0:
            raise serializers.ValidationError({
                "purchase_price": "Price cannot be negative."
            })

        if selling_price is not None and selling_price < 0:
            raise serializers.ValidationError({
                "selling_price": "Price cannot be negative."
            })

        return attrs

class StockTransactionSerializer(serializers.ModelSerializer):

    class Meta:
        model = StockTransaction
        fields = [
            "id",
            "hospital",
            "batch",
            "transaction_type",
            "quantity_change",
            "reference_number",
            "notes",
            "created_at",
        ]

        read_only_fields = [
            "id",
            "hospital",
            "batch",
            "transaction_type",
            "quantity_change",
            "reference_number",
            "notes",
            "created_at",
        ]


class PurchaseItemSerializer(serializers.ModelSerializer):

    class Meta:
        model = PurchaseItem
        fields = [
            "id",
            "medicine",
            "batch_number",
            "manufacturing_date",
            "expiry_date",
            "quantity",
            "unit_price",
            "total_price",
        ]
        read_only_fields = ["id", "total_price"]

    def validate(self, attrs):
        medicine = attrs.get("medicine")


        quantity = attrs.get("quantity")
        unit_price = attrs.get("unit_price")

        if quantity is not None and quantity < 1:
            raise serializers.ValidationError({
                "quantity": "Quantity must be at least 1."
            })

        if unit_price is not None and unit_price < 0:
            raise serializers.ValidationError({
                "unit_price": "Price cannot be negative."
            })

        return attrs


class PurchaseSerializer(serializers.ModelSerializer):

    items = PurchaseItemSerializer(many=True)

    class Meta:
        model = Purchase
        fields = [
            "id",
            "hospital",
            "supplier",
            "purchase_number",
            "purchase_date",
            "subtotal",
            "discount",
            "total_amount",
            "status",
            "notes",
            "items",
            "created_at",
        ]

        read_only_fields = [
            "id",
            "subtotal",
            "total_amount",
            "status",
            "created_at",
        ]

    def validate(self, attrs):
        hospital = attrs.get(
            "hospital",
            self.instance.hospital if self.instance else None,
        )

        supplier = attrs.get(
            "supplier",
            self.instance.supplier if self.instance else None,
        )

        if self.instance and "hospital" in attrs:
            if attrs["hospital"].id != self.instance.hospital_id:
                raise serializers.ValidationError({
                    "hospital": "Hospital cannot be changed."
                })

        if supplier and hospital:
            if supplier.hospital_id != hospital.id:
                raise serializers.ValidationError({
                    "supplier": "Supplier belongs to another hospital."
                })

        if not self.instance and not attrs.get("items"):
            raise serializers.ValidationError({
                "items": "At least one purchase item is required."
            })

        return attrs

    @transaction.atomic
    def create(self, validated_data):
        items_data = validated_data.pop("items")

        purchase = Purchase.objects.create(**validated_data)

        subtotal = 0

        for item_data in items_data:
            medicine = item_data["medicine"]

            if medicine.hospital_id != purchase.hospital_id:
                raise serializers.ValidationError({
                    "medicine": "Medicine belongs to another hospital."
                })

            quantity = item_data["quantity"]
            unit_price = item_data["unit_price"]

            total_price = quantity * unit_price
            subtotal += total_price

            PurchaseItem.objects.create(
                purchase=purchase,
                hospital=purchase.hospital,
                total_price=total_price,
                **item_data,
            )
        if purchase.discount > subtotal:
            raise serializers.ValidationError({
                "discount": "Discount cannot exceed purchase subtotal."
            })

        purchase.subtotal = subtotal
        purchase.total_amount = subtotal - purchase.discount

        purchase.save(update_fields=[
            "subtotal",
            "total_amount",
        ])
        purchase.save(update_fields=[
            "subtotal",
            "total_amount",
        ])

        return purchase
    @transaction.atomic
    def update(self, instance, validated_data):
        if instance.status != Purchase.Status.DRAFT:
            raise serializers.ValidationError({
                "status": "Only draft purchases can be updated."
            })

        items_data = validated_data.pop("items", None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        if instance.supplier.hospital_id != instance.hospital_id:
            raise serializers.ValidationError({
                "supplier": "Supplier belongs to another hospital."
            })

        if items_data is not None:
            if not items_data:
                raise serializers.ValidationError({
                    "items": "At least one purchase item is required."
                })

            instance.items.all().delete()

            subtotal = Decimal("0.00")

            for item_data in items_data:
                medicine = item_data["medicine"]

                if medicine.hospital_id != instance.hospital_id:
                    raise serializers.ValidationError({
                        "medicine": "Medicine belongs to another hospital."
                    })

                quantity = item_data["quantity"]
                unit_price = item_data["unit_price"]

                if quantity < 1 or unit_price < 0:
                    raise serializers.ValidationError({
                        "items": "Invalid quantity or unit price."
                    })

                total_price = quantity * unit_price
                subtotal += total_price

                PurchaseItem.objects.create(
                    purchase=instance,
                    hospital=instance.hospital,
                    total_price=total_price,
                    **item_data,
                )

            if instance.discount > subtotal:
                raise serializers.ValidationError({
                    "discount": "Discount cannot exceed subtotal."
                })

            instance.subtotal = subtotal
            instance.total_amount = subtotal - instance.discount

        instance.save()
        return instance

        return purchase


class MedicineSaleItemSerializer(serializers.ModelSerializer):

    class Meta:
        model = MedicineSaleItem
        fields = [
            "id",
            "batch",
            "prescription_item",
            "quantity",
            "unit_price",
            "discount",
            "total_price",
        ]

        read_only_fields = ["id", "total_price"]


class MedicineSaleSerializer(serializers.ModelSerializer):

    items = MedicineSaleItemSerializer(many=True, read_only=True)

    class Meta:
        model = MedicineSale
        fields = [
            "id",
            "hospital",
            "patient",
            "prescription",
            "invoice_id",
            "sale_number",
            "sale_date",
            "subtotal",
            "discount",
            "total_amount",
            "status",
            "notes",
            "items",
            "created_at",
        ]

        read_only_fields = [
            "id",
            "subtotal",
            "total_amount",
            "status",
            "created_at",
        ]


class MedicineSaleReturnItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = MedicineSaleReturnItem
        fields = [
            "id",
            "sale_item",
            "quantity",
            "unit_price",
            "total_price",
        ]
        read_only_fields = ["id", "unit_price", "total_price"]


class MedicineSaleReturnSerializer(serializers.ModelSerializer):
    items = MedicineSaleReturnItemSerializer(many=True)

    class Meta:
        model = MedicineSaleReturn
        fields = [
            "id",
            "hospital",
            "sale",
            "return_number",
            "reason",
            "total_amount",
            "items",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "return_number",
            "total_amount",
            "created_at",
        ]

@transaction.atomic
def return_medicine_sale(sale_id, hospital, items, reason=""):

    try:
        sale = (
            MedicineSale.objects
            .select_for_update()
            .get(
                id=sale_id,
                hospital=hospital,
                status=MedicineSale.Status.COMPLETED,
            )
        )
    except MedicineSale.DoesNotExist:
        raise ValidationError({
            "sale": "Completed sale not found."
        })

    if not items:
        raise ValidationError({
            "items": "At least one return item is required."
        })

    sale_return = MedicineSaleReturn.objects.create(
        hospital=hospital,
        sale=sale,
        return_number=f"RET-{uuid4().hex[:12].upper()}",
        reason=reason,
    )

    return_total = Decimal("0.00")

    for item_data in items:
        sale_item_id = item_data.get("sale_item_id")

        quantity = validate_positive_integer(
            item_data.get("quantity"),
            "quantity",
        )

        try:
            sale_item = (
                MedicineSaleItem.objects
                .select_for_update()
                .select_related("batch")
                .get(
                    id=sale_item_id,
                    sale=sale,
                    hospital=hospital,
                )
            )
        except MedicineSaleItem.DoesNotExist:
            raise ValidationError({
                "sale_item_id": "Sale item not found."
            })

        already_returned = (
            MedicineSaleReturnItem.objects
            .filter(sale_item=sale_item)
            .aggregate(total=Sum("quantity"))["total"] or 0
        )

        remaining = sale_item.quantity - already_returned

        if quantity > remaining:
            raise ValidationError({
                "quantity": (
                    f"Only {remaining} units can be returned."
                )
            })

        batch = (
            MedicineBatch.objects
            .select_for_update()
            .get(id=sale_item.batch_id, hospital=hospital)
        )

        unit_price = money(sale_item.unit_price)
        item_total = money(
            Decimal(quantity) * unit_price
        )

        batch.quantity_available += quantity
        batch.quantity_received += quantity
        batch.save(update_fields=[
            "quantity_available",
            "quantity_received",
        ])

        MedicineSaleReturnItem.objects.create(
            hospital=hospital,
            sale_return=sale_return,
            sale_item=sale_item,
            quantity=quantity,
            unit_price=unit_price,
            total_price=item_total,
        )

        StockTransaction.objects.create(
            hospital=hospital,
            batch=batch,
            transaction_type=StockTransaction.TransactionType.RETURN,
            quantity_change=quantity,
            reference_number=sale_return.return_number,
            notes="Medicine returned from sale.",
        )

        return_total += item_total

    sale_return.total_amount = money(return_total)
    sale_return.save(update_fields=["total_amount"])

    return sale_return



    # @transaction.atomic
    # def create(self, validated_data):
    #     items_data = validated_data.pop("items")
    #     purchase = Purchase.objects.create(**validated_data)

    #     for item_data in items_data:
    #         medicine = item_data["medicine"]

    #         if medicine.hospital_id != purchase.hospital_id:
    #             raise serializers.ValidationError({
    #                 "medicine": "Medicine belongs to another hospital."
    #             })

    #         quantity = item_data["quantity"]
    #         unit_price = item_data["unit_price"]

    #         item_data["total_price"] = quantity * unit_price

    #         PurchaseItem.objects.create(
    #             purchase=purchase,
    #             hospital=purchase.hospital,
    #             **item_data,
    #         )

    #     return purchase
