
from rest_framework import serializers

from apps.core.models import Employee, Department
from apps.management.models import (
    AssetCategory,
    Asset,
    AssetAllocation,
)


class AssetCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = AssetCategory
        fields = (
            "id",
            "hospital",
            "name",
            "description",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "hospital",
            "created_at",
            "updated_at",
        )


class AssetSerializer(serializers.ModelSerializer):
    class Meta:
        model = Asset
        fields = (
            "id",
            "hospital",
            "category",
            "name",
            "asset_code",
            "description",
            "serial_number",
            "purchase_date",
            "purchase_price",
            "condition",
            "status",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "hospital",
            "status",
            "created_at",
            "updated_at",
        )

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get("request")

        if request and hasattr(request, "management_hospital_id"):
            hospital_id = request.management_hospital_id
            fields["category"].queryset = AssetCategory.objects.filter(
                hospital_id=hospital_id,
                is_active=True,
            )

        return fields


class AssetAllocationSerializer(serializers.ModelSerializer):
    class Meta:
        model = AssetAllocation
        fields = (
            "id",
            "hospital",
            "asset",
            "employee",
            "department",
            "allocated_by",
            "allocated_at",
            "returned_at",
            "notes",
        )
        read_only_fields = (
            "id",
            "hospital",
            "allocated_by",
            "allocated_at",
            "returned_at",
        )

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get("request")

        if request and hasattr(request, "management_hospital_id"):
            hospital_id = request.management_hospital_id

            fields["asset"].queryset = Asset.objects.filter(
                hospital_id=hospital_id,
            )

            fields["employee"].queryset = Employee.objects.filter(
                hospital_id=hospital_id,
            )

            fields["department"].queryset = Department.objects.filter(
                hospital_id=hospital_id,
            )

        return fields

    def validate(self, attrs):
        employee = attrs.get("employee")
        department = attrs.get("department")

        if bool(employee) == bool(department):
            raise serializers.ValidationError(
                "Select exactly one employee or department."
            )

        return attrs
