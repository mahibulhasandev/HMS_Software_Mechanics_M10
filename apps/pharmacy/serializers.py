from decimal import Decimal
import uuid
from rest_framework import serializers

from apps.pharmacy.models import (
    MedicineCategory,
    Manufacturer,
    Supplier,
    Medicine,
    MedicineBatch,
    MedicineSale,
    MedicineSaleItem,
    StockTransaction,
)
from apps.clinic.models import Prescription, PrescriptionItem
from apps.pharmacy.services import get_prescription_dispensing_summary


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
        read_only_fields = ["id", "created_at", "updated_at"]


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
        read_only_fields = ["id", "created_at"]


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
        read_only_fields = ["id", "created_at", "updated_at"]


class MedicineBatchSerializer(serializers.ModelSerializer):
    medicine_name = serializers.CharField(source="medicine.name", read_only=True)

    class Meta:
        model = MedicineBatch
        fields = [
            "id",
            "hospital",
            "medicine",
            "medicine_name",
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
        read_only_fields = ["id", "created_at"]


class MedicineSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    manufacturer_name = serializers.CharField(source="manufacturer.name", read_only=True)
    batches = MedicineBatchSerializer(many=True, read_only=True)
    total_stock = serializers.SerializerMethodField()

    class Meta:
        model = Medicine
        fields = [
            "id",
            "hospital",
            "category",
            "category_name",
            "manufacturer",
            "manufacturer_name",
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
            "batches",
            "total_stock",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        if self.instance is not None:
            if (
                "hospital" in attrs
                and attrs["hospital"] is not None
                and attrs["hospital"].id != self.instance.hospital_id
            ):
                raise serializers.ValidationError({
                    "hospital": "Hospital cannot be changed for an existing medicine."
                })
            target_hospital_id = self.instance.hospital_id
        else:
            target_hospital_id = attrs["hospital"].id if attrs.get("hospital") else None

        if target_hospital_id:
            for relation in ("category", "manufacturer"):
                related = attrs.get(relation)
                if related is not None and related.hospital_id != target_hospital_id:
                    raise serializers.ValidationError({
                        relation: "Selected record must belong to the active hospital."
                    })

        return attrs

    def get_total_stock(self, obj):
        return sum(b.quantity_available for b in obj.batches.all()) if hasattr(obj, "batches") else 0


class PrescribingMedicineSerializer(serializers.ModelSerializer):
    """
    Minimal read-only medicine catalog for prescribing workflows.
    Excludes pricing, suppliers, batches, and inventory quantities.
    """

    class Meta:
        model = Medicine
        fields = [
            "id",
            "medicine_code",
            "name",
            "generic_name",
            "medicine_type",
            "strength",
            "unit",
            "is_active",
        ]
        read_only_fields = fields


class MedicineSaleItemSerializer(serializers.ModelSerializer):
    medicine_name = serializers.CharField(source="batch.medicine.name", read_only=True)
    batch_number = serializers.CharField(source="batch.batch_number", read_only=True)

    class Meta:
        model = MedicineSaleItem
        fields = [
            "id",
            "hospital",
            "sale",
            "batch",
            "batch_number",
            "medicine_name",
            "prescription_item",
            "quantity",
            "unit_price",
            "discount",
            "total_price",
        ]
        read_only_fields = ["id", "total_price"]


class MedicineSaleSerializer(serializers.ModelSerializer):
    items = MedicineSaleItemSerializer(many=True, read_only=True)
    patient_name = serializers.SerializerMethodField()

    class Meta:
        model = MedicineSale
        fields = [
            "id",
            "hospital",
            "patient",
            "patient_name",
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
        read_only_fields = ["id", "created_at"]

    def get_patient_name(self, obj):
        if obj.patient:
            return f"{obj.patient.first_name} {obj.patient.last_name}".strip()
        return None


class StockTransactionSerializer(serializers.ModelSerializer):
    batch_number = serializers.CharField(source="batch.batch_number", read_only=True)
    medicine_name = serializers.CharField(source="batch.medicine.name", read_only=True)

    class Meta:
        model = StockTransaction
        fields = [
            "id",
            "hospital",
            "batch",
            "batch_number",
            "medicine_name",
            "transaction_type",
            "quantity_change",
            "reference_number",
            "notes",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


# ==============================================================================
# CLINIC-PHARMACY INTEGRATION SERIALIZERS
# ==============================================================================

class PharmacyPrescriptionItemSummarySerializer(serializers.Serializer):
    prescription_item_id = serializers.UUIDField()
    medicine_id = serializers.UUIDField(allow_null=True)
    prescribed_quantity = serializers.IntegerField()
    dispensed_quantity = serializers.IntegerField()
    remaining_quantity = serializers.IntegerField()
    is_fully_dispensed = serializers.BooleanField()


class PharmacyPrescriptionSerializer(serializers.ModelSerializer):
    """
    Representation of a clinical prescription tailored for Pharmacy dispensing.
    """
    patient_id = serializers.SerializerMethodField()
    patient_name = serializers.SerializerMethodField()
    doctor_name = serializers.SerializerMethodField()
    dispensing_summary = serializers.SerializerMethodField()
    items = serializers.SerializerMethodField()

    def _get_dispensing_summary(self, obj):
        cache = getattr(self, "_dispensing_summary_cache", None)
        if cache is None:
            cache = self._dispensing_summary_cache = {}
        if obj.pk not in cache:
            cache[obj.pk] = get_prescription_dispensing_summary(obj)
        return cache[obj.pk]

    class Meta:
        model = Prescription
        fields = [
            "id",
            "hospital",
            "consultation",
            "patient_id",
            "patient_name",
            "doctor_name",
            "prescribed_at",
            "notes",
            "is_completed",
            "dispensing_summary",
            "items",
        ]
        read_only_fields = fields

    def get_patient_id(self, obj):
        patient = obj.patient
        return str(patient.id) if patient else None

    def get_patient_name(self, obj):
        patient = obj.patient
        if patient:
            return f"{patient.first_name} {patient.last_name}".strip()
        return None

    def get_doctor_name(self, obj):
        doctor = obj.doctor
        if doctor and hasattr(doctor, "employee") and hasattr(doctor.employee, "user"):
            user = doctor.employee.user
            return f"Dr. {user.first_name} {user.last_name}".strip()
        return str(doctor) if doctor else None

    def get_dispensing_summary(self, obj):
        summary = self._get_dispensing_summary(obj)
        return {
            "status": summary["status"],
            "items_count": len(summary["items"]),
            "items": summary["items"],
        }

    def get_items(self, obj):
        """Return medicine details; dispensing quantities live in dispensing_summary.items."""
        result = []
        prescription_items = list(obj.items.all())
        medicine_ids = [item.medicine_id for item in prescription_items if item.medicine_id]
        catalog_medicines = {
            str(medicine.id): medicine
            for medicine in Medicine.objects.filter(
                id__in=medicine_ids, hospital_id=obj.hospital_id
            )
        }
        for item in prescription_items:
            medicine = catalog_medicines.get(str(item.medicine_id)) if item.medicine_id else None
            catalog_name = medicine.name if medicine else ""
            catalog_generic_name = medicine.generic_name if medicine else ""
            result.append({
                "id": str(item.id),
                "medicine_id": str(item.medicine_id) if item.medicine_id else None,
                "medicine_name": item.manual_medicine_name or catalog_name,
                "medicine_generic_name": catalog_generic_name,
                "manual_medicine_name": item.manual_medicine_name,
                "manual_medicine_details": item.manual_medicine_details,
                "dosage": item.dosage,
                "frequency": item.frequency,
                "duration_days": item.duration_days,
                "quantity": item.quantity,
                "instructions": item.instructions,
            })
        return result


class DispenseItemInputSerializer(serializers.Serializer):
    prescription_item_id = serializers.UUIDField()
    batch_id = serializers.UUIDField()
    quantity = serializers.IntegerField(min_value=1)
    unit_price = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, min_value=Decimal("0.00"))
    discount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, default=Decimal("0.00"), min_value=Decimal("0.00"))


class DispenseRequestSerializer(serializers.Serializer):
    prescription_id = serializers.UUIDField()
    items = DispenseItemInputSerializer(many=True, allow_empty=False)
    discount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, default=Decimal("0.00"), min_value=Decimal("0.00"))
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    sale_number = serializers.CharField(required=False, max_length=50, allow_blank=True)
    invoice_id = serializers.UUIDField(required=False, allow_null=True)
