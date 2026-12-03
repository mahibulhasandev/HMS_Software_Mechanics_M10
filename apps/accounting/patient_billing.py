from django.db import connection
from rest_framework import serializers


def validate_patient_reference(patient_id, visit_id):
    """Validate a new invoice reference without reading clinical data as hms_app."""
    if patient_id is None:
        if visit_id is not None:
            raise serializers.ValidationError({
                "patient_visit_id": "A patient_id is required with a visit."
            })
        return

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT public.accounting_patient_reference_valid(%s::uuid, %s::uuid)",
            [str(patient_id), str(visit_id) if visit_id is not None else None],
        )
        valid = cursor.fetchone()[0]
    if not valid:
        raise serializers.ValidationError({
            "patient_id": "Patient or visit reference is invalid for this hospital."
        })
