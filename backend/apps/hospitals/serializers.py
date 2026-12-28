from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.utils import timezone
from rest_framework import serializers

from apps.core.models import Employee, EmployeeRole, phone_validator
from apps.hospitals.models import Hospital

User = get_user_model()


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


class AssignInitialHospitalAdminSerializer(serializers.Serializer):
    """
    Platform Super Admin input serializer for provisioning the initial
    Hospital Admin (User + Employee with role='hospital_admin') for a hospital.
    """
    first_name = serializers.CharField(max_length=100, required=True)
    last_name = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    email = serializers.EmailField(required=False, allow_null=True, allow_blank=True, default=None)
    phone = serializers.CharField(
        max_length=20,
        required=False,
        allow_null=True,
        allow_blank=True,
        default=None,
        validators=[phone_validator],
    )
    password = serializers.CharField(
        required=True,
        write_only=True,
        style={"input_type": "password"},
    )
    employee_id = serializers.CharField(max_length=50, required=True)
    designation = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
        default="Hospital Administrator",
    )
    joining_date = serializers.DateField(required=False, default=timezone.localdate)

    def validate_password(self, value):
        validate_password(value)
        return value

    def validate(self, attrs):
        hospital = self.context["hospital"]

        if Employee.objects.filter(hospital=hospital, role=EmployeeRole.HOSPITAL_ADMIN).exists():
            raise serializers.ValidationError({
                "non_field_errors": [
                    "This hospital already has a Hospital Admin record. Initial admin provisioning is only allowed once."
                ]
            })

        raw_email = attrs.get("email")
        email = raw_email.strip().lower() if isinstance(raw_email, str) and raw_email.strip() else None
        raw_phone = attrs.get("phone")
        phone = raw_phone.strip() if isinstance(raw_phone, str) and raw_phone.strip() else None

        if not email and not phone:
            raise serializers.ValidationError("Either email or phone number is required.")

        if email and User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError({"email": "A user with this email already exists."})
        if phone and User.objects.filter(phone=phone).exists():
            raise serializers.ValidationError({"phone": "A user with this phone number already exists."})

        employee_id = attrs["employee_id"].strip()
        if not employee_id:
            raise serializers.ValidationError({"employee_id": "Employee ID is required."})
        if Employee.objects.filter(hospital=hospital, employee_id=employee_id).exists():
            raise serializers.ValidationError({
                "employee_id": "An employee with this Employee ID already exists in this hospital."
            })

        designation = (attrs.get("designation") or "").strip() or "Hospital Administrator"
        attrs["first_name"] = attrs["first_name"].strip()
        attrs["last_name"] = (attrs.get("last_name") or "").strip()
        attrs["email"] = email
        attrs["phone"] = phone
        attrs["employee_id"] = employee_id
        attrs["designation"] = designation
        return attrs
