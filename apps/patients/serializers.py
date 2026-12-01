
from django.db import transaction
from rest_framework import serializers
from django.utils import timezone

from .models import Patient, PatientVisit
from .services import generate_visit_number


class PatientSerializer(serializers.ModelSerializer):

    class Meta:
        model = Patient
        fields = "__all__"
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_date_of_birth(self, value):
        if value and value > timezone.localdate():
            raise serializers.ValidationError("Date of birth cannot be in the future.")
        return value


class PatientVisitSerializer(serializers.ModelSerializer):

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
            "created_at",
            "updated_at",
            "patient_details",
        ]

    def create(self, validated_data):
        hospital = validated_data["hospital"]
        visit_dt = validated_data.get("visit_date")
        seq_date = timezone.localdate(visit_dt) if visit_dt else timezone.localdate()
        with transaction.atomic():
            validated_data["visit_number"] = generate_visit_number(
                hospital.id,
                visit_date=seq_date,
            )
            return super().create(validated_data)

    def validate(self, attrs):
        hospital = attrs.get(
            "hospital",
            getattr(self.instance, "hospital", None),
        )
        patient = attrs.get(
            "patient",
            getattr(self.instance, "patient", None),
        )

        if hospital and patient and patient.hospital_id != hospital.id:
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
                allowed_transitions = {
                    PatientVisit.Status.REGISTERED: {
                        PatientVisit.Status.IN_PROGRESS,
                        PatientVisit.Status.CANCELLED,
                    },
                    PatientVisit.Status.IN_PROGRESS: {
                        PatientVisit.Status.CANCELLED,
                    },
                }
                if new_status not in allowed_transitions.get(current_status, set()):
                    raise serializers.ValidationError({
                        "status": f"Invalid status transition from '{current_status}' to '{new_status}'."
                    })

        return attrs
