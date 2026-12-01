
from rest_framework import serializers

from .models import MedicineCategory, Medicine, Supplier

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

