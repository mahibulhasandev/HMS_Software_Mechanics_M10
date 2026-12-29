from django.apps import apps as django_apps
from django.core.exceptions import ValidationError

from apps.core.models import DepartmentType

# Explicit allowlist of department business models that WorkflowTask may reference.
# Never perform arbitrary model imports or unrestricted ContentType lookups.
REFERENCE_REGISTRY = {
    "clinic.Consultation": {
        "allowed_departments": {DepartmentType.CLINICAL},
        "select_related": (),
        "resolve_hospital_id": lambda obj: obj.hospital_id,
        "resolve_patient_visit_id": lambda obj: obj.patient_visit_id,
    },
    "clinic.Prescription": {
        "allowed_departments": {DepartmentType.CLINICAL, DepartmentType.PHARMACY},
        "select_related": ("consultation",),
        "resolve_hospital_id": lambda obj: obj.hospital_id,
        "resolve_patient_visit_id": lambda obj: obj.consultation.patient_visit_id,
    },
    "diagnostic.TestOrder": {
        "allowed_departments": {DepartmentType.CLINICAL, DepartmentType.DIAGNOSTIC},
        "select_related": (),
        "resolve_hospital_id": lambda obj: obj.hospital_id,
        "resolve_patient_visit_id": lambda obj: obj.patient_visit_id,
    },
    "accounting.Invoice": {
        "allowed_departments": {DepartmentType.ACCOUNTING},
        "select_related": (),
        "resolve_hospital_id": lambda obj: obj.hospital_id,
        "resolve_patient_visit_id": lambda obj: obj.patient_visit_id,
    },
}


def validate_department_reference(
    *,
    reference_model: str,
    reference_id,
    hospital_id,
    patient_visit_id,
    department_type: str | None = None,
):
    """
    Validates that a WorkflowTask's (reference_model, reference_id) pair points to an
    allowlisted department model, exists in the DB, and belongs to the same hospital
    and PatientVisit as the workflow.
    """
    if not reference_model or not reference_id:
        raise ValidationError("Both reference_model and reference_id are required together.")

    spec = REFERENCE_REGISTRY.get(reference_model)
    if not spec:
        raise ValidationError({"reference_model": f"Unsupported reference model '{reference_model}'."})

    if department_type and department_type not in spec["allowed_departments"]:
        raise ValidationError({
            "reference_model": f"Department '{department_type}' cannot reference '{reference_model}'."
        })

    app_label, model_name = reference_model.split(".", 1)
    model_cls = django_apps.get_model(app_label, model_name)

    qs = model_cls.objects
    if spec["select_related"]:
        qs = qs.select_related(*spec["select_related"])

    if app_label == "accounting":
        from django.db import transaction
        from apps.accounting.rls import accounting_rls_context

        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                obj = qs.filter(pk=reference_id).first()
    else:
        obj = qs.filter(pk=reference_id).first()
    if obj is None:
        raise ValidationError({"reference_id": f"{reference_model} '{reference_id}' does not exist."})

    obj_hospital_id = spec["resolve_hospital_id"](obj)
    if str(obj_hospital_id) != str(hospital_id):
        raise ValidationError({"reference_id": f"{reference_model} belongs to another hospital."})

    obj_visit_id = spec["resolve_patient_visit_id"](obj)
    if not obj_visit_id or str(obj_visit_id) != str(patient_visit_id):
        raise ValidationError({"reference_id": f"{reference_model} does not belong to this patient visit."})

    return obj
