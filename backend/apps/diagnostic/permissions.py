import uuid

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


def has_inactive_hospital_membership(user, hospital_id=None):
    if not user or not user.is_authenticated:
        return False
    Employee, _, ApprovalStatus, EmploymentStatus = get_employee_model_and_enums()
    if Employee is None:
        return False
    qs = Employee.objects.filter(
        user=user,
        approval_status=ApprovalStatus.APPROVED,
        employment_status=EmploymentStatus.ACTIVE,
    ).exclude(hospital__status="active")
    if hospital_id is not None:
        qs = qs.filter(hospital_id=hospital_id)
    return qs.exists()


def get_active_employee_for_hospital(user, hospital_id):
    if not user or not user.is_authenticated or not hospital_id:
        return None
    Employee, _, ApprovalStatus, EmploymentStatus = get_employee_model_and_enums()
    if Employee is None:
        return None
    return Employee.objects.filter(
        user=user,
        hospital_id=hospital_id,
        hospital__status="active",
        approval_status=ApprovalStatus.APPROVED,
        employment_status=EmploymentStatus.ACTIVE,
    ).first()


def get_hospital_user_id(user, hospital_id):
    """
    Return the hospital Employee UUID where available. Fall back to a UUID
    authenticated user ID; integer auth.User IDs are not coerced into fake UUIDs.
    """
    employee = get_active_employee_for_hospital(user, hospital_id)
    if employee is not None:
        return employee.id
    raw_id = getattr(user, "id", None)
    try:
        return uuid.UUID(str(raw_id))
    except (TypeError, ValueError, AttributeError):
        return None


def resolve_request_hospital_id(request, obj=None, raise_on_conflict=True):
    header_hid = request.headers.get("X-Hospital-ID")
    query_hid = request.query_params.get("hospital_id") or request.query_params.get("hospital")
    body_hid = (
        (request.data.get("hospital_id") or request.data.get("hospital"))
        if hasattr(request, "data") and isinstance(request.data, dict)
        else None
    )

    normalized_provided = []
    for raw in (header_hid, query_hid, body_hid):
        if raw in (None, ""):
            continue
        cleaned = str(raw).strip()
        if not cleaned:
            continue
        try:
            normalized_provided.append(str(uuid.UUID(cleaned)))
        except (ValueError, TypeError, AttributeError):
            raise ValidationError({"hospital_id": "Invalid hospital UUID."})

    unique_provided = set(normalized_provided)
    if raise_on_conflict and len(unique_provided) > 1:
        raise ValidationError({
            "hospital_id": "Conflicting hospital identifiers provided across header, query, or payload."
        })

    req_hid = normalized_provided[0] if normalized_provided else None
    if obj is not None and getattr(obj, "hospital_id", None):
        obj_hid = str(obj.hospital_id)
        if raise_on_conflict and req_hid and req_hid != obj_hid:
            raise PermissionDenied("Requested hospital does not match the target record's hospital.")
        return obj_hid

    return req_hid


class IsHospitalStaffForDiagnostic(permissions.BasePermission):
    """
    Hospital-scoped RBAC. If the Employee model is not installed, only
    superusers are allowed; global is_staff is not sufficient for tenant access.
    """

    message = "You do not have authorized, active staff access for this hospital."

    def allowed_roles(self, request, EmployeeRole, view=None):
        action_name = getattr(view, "action", None)
        view_name = view.__class__.__name__ if view is not None else ""
        lab_processing_roles = {
            EmployeeRole.HOSPITAL_ADMIN,
            EmployeeRole.LAB_TECHNICIAN,
        }

        # Result entry and item processing are Diagnostic department actions.
        # Doctors may create orders, but must not enter lab results or complete
        # order items through generic model endpoints.
        if view_name == "TestResultViewSet" and request.method not in permissions.SAFE_METHODS:
            return lab_processing_roles
        if view_name == "DiagnosticReportViewSet" and action_name in (
            "create",
            "update",
            "partial_update",
            "submit_for_verification",
        ):
            return lab_processing_roles
        if view_name == "TestOrderItemViewSet" and action_name in ("update", "partial_update"):
            return lab_processing_roles
        if view_name == "TestOrderViewSet" and action_name == "cancel":
            return lab_processing_roles
        if view_name == "TestOrderViewSet" and action_name in ("update", "partial_update"):
            if "status" in getattr(request, "data", {}):
                return lab_processing_roles

        if view_name in ("TestCategoryViewSet", "DiagnosticTestViewSet") and request.method not in permissions.SAFE_METHODS:
            return {EmployeeRole.HOSPITAL_ADMIN}
        if action_name == "patient_lookup":
            return {
                EmployeeRole.HOSPITAL_ADMIN,
                EmployeeRole.LAB_TECHNICIAN,
                EmployeeRole.DOCTOR,
                EmployeeRole.RECEPTIONIST,
            }

        if action_name == "attach_to_invoice":
            return {
                EmployeeRole.HOSPITAL_ADMIN,
                EmployeeRole.ACCOUNTANT,
            }
        if action_name in ("verify", "reject", "issue_access_token", "revoke_access_tokens"):
            return {
                EmployeeRole.HOSPITAL_ADMIN,
                EmployeeRole.DOCTOR,
            }
        if action_name == "collect_sample":
            return {
                EmployeeRole.HOSPITAL_ADMIN,
                EmployeeRole.LAB_TECHNICIAN,
                EmployeeRole.NURSE,
            }

        read_roles = {
            EmployeeRole.HOSPITAL_ADMIN,
            EmployeeRole.LAB_TECHNICIAN,
            EmployeeRole.DOCTOR,
            EmployeeRole.NURSE,
            EmployeeRole.RECEPTIONIST,
            EmployeeRole.ACCOUNTANT,
        }
        write_roles = {
            EmployeeRole.HOSPITAL_ADMIN,
            EmployeeRole.LAB_TECHNICIAN,
            EmployeeRole.DOCTOR,
            EmployeeRole.RECEPTIONIST,
        }
        if request.method in permissions.SAFE_METHODS:
            if (
                view_name in ("TestResultViewSet", "DiagnosticReportViewSet")
                or action_name == "patient_history"
            ):
                return read_roles - {EmployeeRole.ACCOUNTANT}
            return read_roles
        if request.method in ("POST", "PUT", "PATCH"):
            return write_roles
        if request.method == "DELETE":
            return {EmployeeRole.HOSPITAL_ADMIN}
        return set()

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated or not request.user.is_active:
            return False
        if request.user.is_superuser:
            return True

        Employee, EmployeeRole, ApprovalStatus, EmploymentStatus = (
            get_employee_model_and_enums()
        )
        if Employee is None:
            return False

        hospital_id = resolve_request_hospital_id(request)
        if hospital_id:
            employee = get_active_employee_for_hospital(request.user, hospital_id)
            if not employee:
                if has_inactive_hospital_membership(request.user, hospital_id):
                    self.message = "This hospital is currently suspended or inactive."
                return False
            request.active_employee = employee
            return employee.role in self.allowed_roles(request, EmployeeRole, view)

        has_active = Employee.objects.filter(
            user=request.user,
            hospital__status="active",
            role__in=self.allowed_roles(request, EmployeeRole, view),
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        ).exists()
        if not has_active and has_inactive_hospital_membership(request.user):
            self.message = "Your hospital is currently suspended or inactive."
        return has_active

    def has_object_permission(self, request, view, obj):
        if not request.user or not request.user.is_authenticated or not request.user.is_active:
            return False
        if request.user.is_superuser:
            return True

        Employee, EmployeeRole, _, _ = get_employee_model_and_enums()
        if Employee is None:
            return False

        hospital_id = resolve_request_hospital_id(request, obj=obj)
        employee = get_active_employee_for_hospital(request.user, hospital_id)
        if not employee:
            return False
        request.active_employee = employee
        return employee.role in self.allowed_roles(request, EmployeeRole, view)
