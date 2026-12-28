from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.doctors.models import Doctor, DoctorDepartment, DoctorSpecialization
from apps.core.models import Employee
from apps.clinic.permissions import get_hospital_id_from_request


class DoctorDepartmentSerializer(serializers.ModelSerializer):
    hospital_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = DoctorDepartment
        fields = ["id", "hospital_id", "name", "description", "is_active"]
        read_only_fields = fields


class DoctorDepartmentWriteSerializer(serializers.ModelSerializer):
    hospital_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = DoctorDepartment
        fields = ["id", "hospital_id", "name", "description", "is_active"]
        read_only_fields = ["id", "hospital_id"]

    def validate_name(self, value):
        cleaned = (value or "").strip()
        if not cleaned:
            raise serializers.ValidationError("Department name is required.")
        request = self.context.get("request")
        hospital_id = get_hospital_id_from_request(request) if request else None
        if hospital_id:
            qs = DoctorDepartment.objects.filter(hospital_id=hospital_id, name__iexact=cleaned)
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    "A doctor department with this name already exists in this hospital."
                )
        return cleaned


class DoctorSerializer(serializers.ModelSerializer):
    """Secure serializer for the ``Doctor`` model.

    * ``id``, ``hospital``, ``created_at`` and ``updated_at`` are read‑only.
    * ``department``, ``specialization`` and ``employee`` are represented by primary‑key IDs.
    * All tenant‑isolation checks are performed against the hospital resolved from the request
      (``X-Hospital-ID`` header or the fallback logic used elsewhere in the project).
    * Model‐level ``clean()`` is invoked after field validation to guarantee the same
      constraints as the model itself.
    """

    # Read‑only fields – expose only the identifier for ``hospital``
    id = serializers.ReadOnlyField()
    hospital = serializers.ReadOnlyField(source="hospital.id")
    created_at = serializers.ReadOnlyField()
    updated_at = serializers.ReadOnlyField()

    # Relation fields – use primary‑key representation
    department = serializers.PrimaryKeyRelatedField(
        queryset=DoctorDepartment.objects.all()
    )
    specialization = serializers.PrimaryKeyRelatedField(
        queryset=DoctorSpecialization.objects.all(),
        allow_null=True,
        required=False,
    )
    employee = serializers.PrimaryKeyRelatedField(
        queryset=Employee.objects.all(),
        allow_null=True,
        required=False,
    )

    class Meta:
        model = Doctor
        fields = [
            "id",
            "hospital",
            "department",
            "specialization",
            "employee",
            "doctor_code",
            "first_name",
            "last_name",
            "gender",
            "date_of_birth",
            "phone",
            "email",
            "address",
            "profile_picture",
            "registration_number",
            "qualifications",
            "experience_years",
            "employment_type",
            "consultation_fee",
            "follow_up_fee",
            "status",
            "joined_date",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ("id", "hospital", "created_at", "updated_at")

    # ---------------------------------------------------------------------
    # Helper to fetch the tenant hospital from the request context.
    # ---------------------------------------------------------------------
    def _get_hospital_id(self):
        request = self.context.get("request")
        if not request:
            raise serializers.ValidationError({"hospital": "Request context is required for tenant resolution."})
        hospital_id = get_hospital_id_from_request(request)
        if not hospital_id:
            raise serializers.ValidationError({"hospital": "Hospital context (X-Hospital-ID header) is required."})
        return hospital_id

    # ---------------------------------------------------------------------
    # Field‑level validation
    # ---------------------------------------------------------------------
    def validate_department(self, value: DoctorDepartment):
        hospital_id = self._get_hospital_id()
        if str(value.hospital_id) != str(hospital_id):
            raise serializers.ValidationError("Department must belong to the current hospital.")
        if not value.is_active:
            raise serializers.ValidationError("Doctor department is inactive.")
        return value

    def validate_specialization(self, value: DoctorSpecialization):
        if value is None:
            return value
        hospital_id = self._get_hospital_id()
        if str(value.hospital_id) != str(hospital_id):
            raise serializers.ValidationError("Specialization must belong to the current hospital.")
        # ``department`` validation runs first; we will cross‑check later in ``validate``
        return value

    def validate_employee(self, value: Employee):
        if value is None:
            return value
        hospital_id = self._get_hospital_id()
        errors = []
        if str(value.hospital_id) != str(hospital_id):
            errors.append("Employee must belong to the current hospital.")
        if value.role != "doctor":
            errors.append("Employee role must be doctor.")
        if value.approval_status != "approved":
            errors.append("Employee must be approved.")
        if value.employment_status != "active":
            errors.append("Employee must be active.")
        current_doctor_id = getattr(self.instance, "pk", None)
        if Doctor.objects.filter(employee_id=value.pk).exclude(pk=current_doctor_id).exists():
            errors.append("Employee already has a Doctor profile.")
        if errors:
            raise serializers.ValidationError(errors)
        return value

    def validate_consultation_fee(self, value):
        if value < 0:
            raise serializers.ValidationError("Consultation fee cannot be negative.")
        return value

    def validate_follow_up_fee(self, value):
        if value < 0:
            raise serializers.ValidationError("Follow‑up fee cannot be negative.")
        return value

    def validate_experience_years(self, value):
        if value < 0:
            raise serializers.ValidationError("Experience years cannot be negative.")
        return value

    # ---------------------------------------------------------------------
    # Cross‑field validation – also invokes model.clean()
    # ---------------------------------------------------------------------
    def validate(self, attrs):
        # Ensure specialization belongs to the selected department (if both provided)
        spec = attrs.get("specialization")
        dept = attrs.get("department")
        if spec and dept and spec.department_id != dept.id:
            raise serializers.ValidationError({"specialization": "Specialization must belong to the selected department."})

        # Attach the resolved hospital to the attrs for model creation / update
        hospital_id = self._get_hospital_id()
        attrs["hospital_id"] = hospital_id

        # Run model‑level validation (clean()) without persisting.
        # ``self.instance`` is None on create; on update we build a temporary instance.
        try:
            if self.instance:
                # Update path – assign new values onto the existing instance copy
                for key, value in attrs.items():
                    setattr(self.instance, key, value)
                self.instance.full_clean()
            else:
                # Create path – instantiate a temporary model
                temp = Doctor(**attrs)
                temp.full_clean()
        except DjangoValidationError as exc:
            # Convert Django's ValidationError to DRF's format
            raise serializers.ValidationError(exc.message_dict)

        return attrs

    # ---------------------------------------------------------------------
    # Ensure the ``hospital`` field is never taken from client data.
    # ---------------------------------------------------------------------
    def create(self, validated_data):
        hospital_id = validated_data.pop("hospital_id")
        doctor = Doctor.objects.create(hospital_id=hospital_id, **validated_data)
        return doctor

    def update(self, instance, validated_data):
        # ``hospital`` is immutable – ignore any client‑provided value.
        validated_data.pop("hospital_id", None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        return instance
