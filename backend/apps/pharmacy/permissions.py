import uuid
from rest_framework import permissions
from apps.patients.permissions import (
    get_active_employee_for_hospital,
    get_employee_model_and_enums,
)


def get_hospital_id_from_request(request, view=None):
    """
    Extracts and validates a hospital UUID from the request header, query parameters,
    or request body (dictionary payload). Returns a valid UUID string or None.
    """
    query_params = getattr(request, "query_params", getattr(request, "GET", {}))
    raw_data = getattr(request, "data", None)
    headers = getattr(request, "headers", {})

    raw_hospital_id = (
        headers.get("X-Hospital-ID")
        or query_params.get("hospital")
        or query_params.get("hospital_id")
        or (raw_data.get("hospital") if isinstance(raw_data, dict) else None)
        or (raw_data.get("hospital_id") if isinstance(raw_data, dict) else None)
        or getattr(view, "hospital_id", None)
    )
    if not raw_hospital_id:
        return None

    try:
        return str(uuid.UUID(str(raw_hospital_id)))
    except (ValueError, TypeError, AttributeError):
        return None


class BasePharmacyPermission(permissions.BasePermission):
    """
    Base permission for Pharmacy Department operations:
    - Rejects unauthenticated requests.
    - Superusers are granted platform administrative access.
    - Resolves the hospital context from header 'X-Hospital-ID', query parameter 'hospital' / 'hospital_id',
      or request data 'hospital' / 'hospital_id'.
    - Validates that the user has an ACTIVE and APPROVED Employee record in that hospital.
    - Sets request.active_employee according to the project convention.
    """

    allowed_roles = set()
    message = "You do not have active, approved employee access for this hospital."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False

        if request.user.is_superuser:
            return True

        hospital_id = get_hospital_id_from_request(request, view)
        if not hospital_id:
            self.message = "Hospital context (X-Hospital-ID header or hospital parameter) is required."
            return False

        employee = get_active_employee_for_hospital(request.user, hospital_id)
        if not employee:
            self.message = "You do not have active, approved employee access for this hospital."
            return False

        request.active_employee = employee

        if self.allowed_roles and employee.role not in self.allowed_roles:
            self.message = f"Role '{employee.role}' does not have permission to perform this action."
            return False

        return True

    def has_object_permission(self, request, view, obj):
        if not request.user or not request.user.is_authenticated:
            return False

        if request.user.is_superuser:
            return True

        hospital_id = getattr(obj, "hospital_id", None)
        if not hospital_id:
            return False

        employee = get_active_employee_for_hospital(request.user, str(hospital_id))
        if not employee:
            return False

        request.active_employee = employee

        if self.allowed_roles and employee.role not in self.allowed_roles:
            return False

        return True


class IsPharmacyStaff(BasePharmacyPermission):
    """
    Grants access to Pharmacists and Hospital Admins.
    Doctors and nurses have read access where appropriate.
    """

    def __init__(self):
        Employee, EmployeeRole, ApprovalStatus, EmploymentStatus = get_employee_model_and_enums()
        if EmployeeRole:
            self.allowed_roles = {
                EmployeeRole.HOSPITAL_ADMIN,
                EmployeeRole.PHARMACIST,
            }
        else:
            self.allowed_roles = {"hospital_admin", "pharmacist"}


class IsPharmacyCatalogPermission(IsPharmacyStaff):
    """
    Pharmacy catalog permission:
    - GET/HEAD/OPTIONS/POST/PUT/PATCH: Pharmacists and Hospital Admins.
    - DELETE: Strictly Hospital Admins (and superusers).
    """

    def _is_delete_allowed(self, request):
        if request.user.is_superuser:
            return True
        employee = getattr(request, "active_employee", None)
        Employee, EmployeeRole, _, _ = get_employee_model_and_enums()
        admin_role = EmployeeRole.HOSPITAL_ADMIN if EmployeeRole else "hospital_admin"
        return employee is not None and employee.role == admin_role

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        if request.method == "DELETE" and not self._is_delete_allowed(request):
            self.message = "Only a Hospital Administrator can delete pharmacy catalog records."
            return False
        return True

    def has_object_permission(self, request, view, obj):
        if not super().has_object_permission(request, view, obj):
            return False
        if request.method == "DELETE" and not self._is_delete_allowed(request):
            self.message = "Only a Hospital Administrator can delete pharmacy catalog records."
            return False
        return True


class IsPharmacistOrAdmin(BasePharmacyPermission):
    """
    Grants dispensing and stock manipulation access strictly to Pharmacists and Hospital Admins.
    """

    def __init__(self):
        Employee, EmployeeRole, ApprovalStatus, EmploymentStatus = get_employee_model_and_enums()
        if EmployeeRole:
            self.allowed_roles = {
                EmployeeRole.HOSPITAL_ADMIN,
                EmployeeRole.PHARMACIST,
            }
        else:
            self.allowed_roles = {"hospital_admin", "pharmacist"}


class IsPrescribingCatalogReader(BasePharmacyPermission):
    """
    Strictly read-only access to the minimal prescribing medicine catalog.
    Permits SAFE_METHODS only for Doctors, Pharmacists, and Hospital Admins
    within the active hospital.
    """

    def __init__(self):
        Employee, EmployeeRole, ApprovalStatus, EmploymentStatus = get_employee_model_and_enums()
        if EmployeeRole:
            self.allowed_roles = {
                EmployeeRole.HOSPITAL_ADMIN,
                EmployeeRole.PHARMACIST,
                EmployeeRole.DOCTOR,
            }
        else:
            self.allowed_roles = {"hospital_admin", "pharmacist", "doctor"}

    def has_permission(self, request, view):
        if request.method not in permissions.SAFE_METHODS:
            self.message = "Prescribing catalog is strictly read-only."
            return False
        return super().has_permission(request, view)

    def has_object_permission(self, request, view, obj):
        if request.method not in permissions.SAFE_METHODS:
            return False
        return super().has_object_permission(request, view, obj)
