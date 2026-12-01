
from rest_framework import serializers

from apps.management.models import (
    AssetCategory,
    Asset,
    AssetAllocation,
)


def get_request_hospital_id(serializer):
    request = serializer.context.get("request")

    if request:
        return (
            request.headers.get("X-Hospital-ID")
            or request.query_params.get("hospital")
        )

    return None


class AssetCategorySerializer(serializers.ModelSerializer):

    class Meta:
        model = AssetCategory
        fields = "__all__"
        read_only_fields = [
            "id",
            "hospital",
            "created_at",
            "updated_at",
        ]


class AssetSerializer(serializers.ModelSerializer):

    class Meta:
        model = Asset
        fields = "__all__"
        read_only_fields = [
            "id",
            "hospital",
            "created_at",
            "updated_at",
        ]

    def validate_category(self, category):
        hospital_id = get_request_hospital_id(self)

        if not hospital_id and self.instance:
            hospital_id = self.instance.hospital_id

        if hospital_id and str(category.hospital_id) != str(hospital_id):
            raise serializers.ValidationError(
                "Category must belong to the selected hospital."
            )

        if not category.is_active:
            raise serializers.ValidationError(
                "Cannot use an inactive category."
            )

        return category


class AssetAllocationSerializer(serializers.ModelSerializer):

    class Meta:
        model = AssetAllocation
        fields = "__all__"
        read_only_fields = [
            "id",
            "hospital",
            "allocated_by",
            "allocated_at",
            "returned_at",
        ]

    def validate(self, attrs):
        instance = self.instance

        asset = attrs.get(
            "asset",
            instance.asset if instance else None,
        )

        employee = attrs.get(
            "employee",
            instance.employee if instance else None,
        )

        department = attrs.get(
            "department",
            instance.department if instance else None,
        )

        hospital_id = get_request_hospital_id(self)

        if not hospital_id and instance:
            hospital_id = instance.hospital_id

        if bool(employee) == bool(department):
            raise serializers.ValidationError(
                "Select exactly one employee or department."
            )

        if asset and hospital_id:
            if str(asset.hospital_id) != str(hospital_id):
                raise serializers.ValidationError({
                    "asset": "Asset must belong to the selected hospital."
                })

        if employee and hospital_id:
            if str(employee.hospital_id) != str(hospital_id):
                raise serializers.ValidationError({
                    "employee": "Employee must belong to the selected hospital."
                })

        if department and hospital_id:
            if str(department.hospital_id) != str(hospital_id):
                raise serializers.ValidationError({
                    "department": "Department must belong to the selected hospital."
                })

        return attrs
