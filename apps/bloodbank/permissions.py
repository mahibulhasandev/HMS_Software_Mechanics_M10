from django.apps import apps
from rest_framework import permissions
from rest_framework.exceptions import PermissionDenied, ValidationError


def get_employee_model_and_enums():
    if not (apps.is_installed("core") or apps.is_installed("apps.core")):
        return None, None, None, None
    try:
        Employee = apps.get_model("core", "Employee")
        from apps.core.models import ApprovalStatus, EmployeeRole, EmploymentStatus

        return Employee, EmployeeRole, ApprovalStatus, EmploymentStatus
    except (LookupError, ImportError):
        return None, None, None, None


def get_active_employee_for_hospital(user, hospital_id):
    if not user or not user.is_authenticated or not hospital_id:
        return None
    Employee, _, ApprovalStatus, EmploymentStatus = get_employee_model_and_enums()
    if Employee is None:
        return None
    return Employee.objects.filter(
        user=user,
        hospital_id=hospital_id,
        approval_status=ApprovalStatus.APPROVED,
        employment_status=EmploymentStatus.ACTIVE,
    ).first()


def get_active_user_hospital_ids(user, allowed_roles=None):
    if not user or not user.is_authenticated:
        return []
    Employee, _, ApprovalStatus, EmploymentStatus = get_employee_model_and_enums()
    if Employee is None:
        return []
    qs = Employee.objects.filter(
        user=user,
        approval_status=ApprovalStatus.APPROVED,
        employment_status=EmploymentStatus.ACTIVE,
    )
    if allowed_roles is not None:
        qs = qs.filter(role__in=allowed_roles)
    return list(qs.values_list("hospital_id", flat=True))


def resolve_request_hospital_id(request, obj=None, raise_on_conflict=True):
    header_hid = request.headers.get("X-Hospital-ID")
    query_hid = request.query_params.get("hospital_id") or request.query_params.get("hospital")
    body_hid = (
        (request.data.get("hospital_id") or request.data.get("hospital"))
        if hasattr(request, "data") and isinstance(request.data, dict)
        else None
    )

    provided = [
        str(v).strip() for v in (header_hid, query_hid, body_hid) if v not in (None, "")
    ]
    if raise_on_conflict and len(set(provided)) > 1:
        raise ValidationError(
            {
                "hospital": (
                    "Conflicting hospital identifiers provided across header, query, or payload."
                )
            }
        )

    req_hid = str(header_hid or query_hid or body_hid or "").strip() or None
    if obj is not None and getattr(obj, "hospital_id", None):
        obj_hid = str(obj.hospital_id)
        if raise_on_conflict and req_hid and req_hid != obj_hid:
            raise PermissionDenied(
                "Requested hospital does not match the target record's hospital."
            )
        return obj_hid

    return req_hid


class IsHospitalStaffForBloodBank(permissions.BasePermission):
    """
    Hospital-scoped RBAC for Blood Bank endpoints.
    - Superusers have full platform access.
    - Blood Bank Staff and Hospital Admins have full operational access within their hospital.
    - Doctors & Nurses can read inventory/requests and create/update blood requests.
    - Lab Technicians can read and record screening/crossmatch tests.
    - Only Hospital Admins (or superusers) can delete records.
    """

    message = "You do not have authorized, active staff access for this hospital's Blood Bank."

    def allowed_roles(self, request, EmployeeRole, view=None):
        basename = getattr(view, "basename", "")
        action_name = getattr(view, "action", None)

        if request.method in permissions.SAFE_METHODS:
            return {
                EmployeeRole.HOSPITAL_ADMIN,
                EmployeeRole.BLOOD_BANK_STAFF,
                EmployeeRole.DOCTOR,
                EmployeeRole.NURSE,
                EmployeeRole.LAB_TECHNICIAN,
                EmployeeRole.RECEPTIONIST,
            }

        if request.method == "DELETE":
            return {EmployeeRole.HOSPITAL_ADMIN}

        if basename in ("blood-request", "blood-request-item") and action_name in (
            "create",
            "update",
            "partial_update",
        ):
            return {
                EmployeeRole.HOSPITAL_ADMIN,
                EmployeeRole.BLOOD_BANK_STAFF,
                EmployeeRole.DOCTOR,
                EmployeeRole.NURSE,
            }

        if basename in ("blood-screening-test", "crossmatch-test"):
            return {
                EmployeeRole.HOSPITAL_ADMIN,
                EmployeeRole.BLOOD_BANK_STAFF,
                EmployeeRole.LAB_TECHNICIAN,
            }

        return {
            EmployeeRole.HOSPITAL_ADMIN,
            EmployeeRole.BLOOD_BANK_STAFF,
        }

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return True

        Employee, EmployeeRole, ApprovalStatus, EmploymentStatus = (
            get_employee_model_and_enums()
        )
        if Employee is None:
            return False

        roles = self.allowed_roles(request, EmployeeRole, view=view)
        hospital_id = resolve_request_hospital_id(request, raise_on_conflict=True)

        if hospital_id:
            employee = get_active_employee_for_hospital(user, hospital_id)
            if not employee or employee.role not in roles:
                return False
            request.active_employee = employee
            return True

        return Employee.objects.filter(
            user=user,
            role__in=roles,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        ).exists()

    def has_object_permission(self, request, view, obj):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return True

        Employee, EmployeeRole, _, _ = get_employee_model_and_enums()
        if Employee is None:
            return False

        roles = self.allowed_roles(request, EmployeeRole, view=view)

        # Hospital-private models
        if hasattr(obj, "hospital_id") and obj.hospital_id:
            hospital_id = resolve_request_hospital_id(request, obj=obj, raise_on_conflict=True)
            employee = get_active_employee_for_hospital(user, hospital_id)
            return bool(employee and employee.role in roles)

        # Inter-hospital network models: user must belong to one of the participating hospitals
        participant_ids = []
        for field in (
            "requester_hospital_id",
            "receiver_hospital_id",
            "requesting_hospital_id",
            "responding_hospital_id",
            "sending_hospital_id",
            "receiving_hospital_id",
        ):
            val = getattr(obj, field, None)
            if val:
                participant_ids.append(val)

        if participant_ids:
            user_hids = set(get_active_user_hospital_ids(user, allowed_roles=roles))
            return bool(user_hids.intersection(participant_ids))

        return False
