from rest_framework import serializers
from apps.hospitals.models import Hospital


class PlatformHospitalSerializer(serializers.ModelSerializer):
    """
    Serializer for Platform Super Admin.
    Full access to all hospital attributes including registration number, status, and timezone.
    """
    class Meta:
        model = Hospital
        fields = [
            "id",
            "registration_number",
            "name",
            "address",
            "phone",
            "email",
            "status",
            "timezone",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_registration_number(self, value):
        if value:
            value = value.strip()
            qs = Hospital.objects.filter(registration_number__iexact=value)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError("A hospital with this registration number already exists.")
        return value


class HospitalProfileSerializer(serializers.ModelSerializer):
    """
    Serializer for Hospital Admin to view and update their own hospital.
    Strictly forbids modifying protected tenant fields:
    - id
    - registration_number
    - status
    - created_at, updated_at
    Only contact, name, address, phone, email, and timezone are mutable.
    """
    class Meta:
        model = Hospital
        fields = [
            "id",
            "registration_number",
            "name",
            "address",
            "phone",
            "email",
            "status",
            "timezone",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "registration_number",
            "status",
            "created_at",
            "updated_at",
        ]
