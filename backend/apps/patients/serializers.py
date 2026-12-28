
from django.db import transaction
from rest_framework import serializers
from django.utils import timezone

from .models import Patient, PatientVisit
from .services import (
    generate_patient_number,
    generate_visit_number,
    resolve_hospital_local_date,
)


class PatientSerializer(serializers.ModelSerializer):
    patient_number = serializers.CharField(
        max_length=50,
        required=False,
        allow_blank=True,
    )

    class Meta:
        model = Patient
        fields = "__all__"
        read_only_fields = ["id", "created_at", "updated_at"]
        # Disable auto-generated UniqueTogetherValidator so patient_number can be
        # omitted for auto-generation; explicit values are validated below.
        validators = []

    def create(self, validated_data):
        hospital = validated_data["hospital"]
        raw_number = (validated_data.get("patient_number") or "").strip()
        with transaction.atomic():
            if not raw_number:
                reg_date = resolve_hospital_local_date(hospital)
                validated_data["patient_number"] = generate_patient_number(
                    hospital.id,
                    reg_date=reg_date,
                )
            else:
                validated_data["patient_number"] = raw_number
            return super().create(validated_data)

    def validate_date_of_birth(self, value):
        if value and value > timezone.localdate():
            raise serializers.ValidationError("Date of birth cannot be in the future.")
        return value

    def validate(self, attrs):
        if (
            self.instance is not None
            and "hospital" in attrs
            and attrs["hospital"] is not None
            and attrs["hospital"].id != self.instance.hospital_id
        ):
            raise serializers.ValidationError({
                "hospital": "Hospital cannot be changed for an existing patient."
            })

        hospital = self.instance.hospital if self.instance is not None else attrs.get("hospital")
        raw_number = attrs.get("patient_number")
        if hospital is not None and raw_number is not None:
            cleaned_number = raw_number.strip()
            if cleaned_number:
                dup_qs = Patient.objects.filter(
                    hospital_id=hospital.id,
                    patient_number=cleaned_number,
                )
                if self.instance is not None:
                    dup_qs = dup_qs.exclude(pk=self.instance.pk)
                if dup_qs.exists():
                    raise serializers.ValidationError({
                        "patient_number": "A patient with this patient number already exists in this hospital."
                    })
            attrs["patient_number"] = cleaned_number

        return attrs


class AccountantPatientVisitSerializer(serializers.ModelSerializer):
    """
    Minimal billing-safe PatientVisit representation for accountant access.
    Excludes embedded patient demographics (patient_details) and clinical notes.
    """

    class Meta:
        model = PatientVisit
        fields = [
            "id",
            "hospital",
            "patient",
            "visit_number",
            "visit_type",
            "visit_date",
            "status",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class PatientVisitSerializer(serializers.ModelSerializer):

    visit_date = serializers.DateTimeField(required=False)
    patient_details = PatientSerializer(
        source="patient",
        read_only=True,
    )

    class Meta:
        model = PatientVisit
        fields = "__all__"
        read_only_fields = [
            "id",
            "visit_number",
            "cancellation_reason",
            "cancelled_at",
            "created_at",
            "updated_at",
            "patient_details",
        ]

    def create(self, validated_data):
        hospital = validated_data["hospital"]
        if validated_data.get("visit_date") is None:
            validated_data["visit_date"] = timezone.now()
        seq_date = resolve_hospital_local_date(hospital, validated_data["visit_date"])
        with transaction.atomic():
            validated_data["visit_number"] = generate_visit_number(
                hospital.id,
                visit_date=seq_date,
            )
            return super().create(validated_data)

    def validate(self, attrs):
        if self.instance is not None:
            if (
                "hospital" in attrs
                and attrs["hospital"] is not None
                and attrs["hospital"].id != self.instance.hospital_id
            ):
                raise serializers.ValidationError({
                    "hospital": "Hospital cannot be changed for an existing patient visit."
                })
            hospital_id = self.instance.hospital_id
        else:
            hospital = attrs.get("hospital")
            hospital_id = hospital.id if hospital else None

        patient = attrs.get(
            "patient",
            getattr(self.instance, "patient", None),
        )

        if hospital_id and patient and patient.hospital_id != hospital_id:
            raise serializers.ValidationError({
                "patient": "Patient does not belong to this hospital."
            })

        if not self.instance:
            initial_status = attrs.get("status")
            if initial_status in (PatientVisit.Status.COMPLETED, PatientVisit.Status.CANCELLED):
                raise serializers.ValidationError({
                    "status": "New patient visits cannot be created with completed or cancelled status."
                })
        elif "status" in attrs:
            current_status = self.instance.status
            new_status = attrs["status"]
            if new_status != current_status:
                if current_status in (PatientVisit.Status.COMPLETED, PatientVisit.Status.CANCELLED):
                    raise serializers.ValidationError({
                        "status": f"Cannot change status of a {current_status} patient visit."
                    })
                if new_status == PatientVisit.Status.COMPLETED:
                    raise serializers.ValidationError({
                        "status": "Patient visit status cannot be manually set to completed via this endpoint."
                    })
                if new_status == PatientVisit.Status.CANCELLED:
                    raise serializers.ValidationError({
                        "status": "Use POST /api/patient-visits/{id}/cancel/ to cancel a patient visit."
                    })
                allowed_transitions = {
                    PatientVisit.Status.REGISTERED: {
                        PatientVisit.Status.IN_PROGRESS,
                    },
                    PatientVisit.Status.IN_PROGRESS: set(),
                }
                if new_status not in allowed_transitions.get(current_status, set()):
                    raise serializers.ValidationError({
                        "status": f"Invalid status transition from '{current_status}' to '{new_status}'."
                    })

        return attrs
