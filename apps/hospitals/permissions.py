from rest_framework import permissions
from apps.core.models import EmployeeRole, ApprovalStatus, EmploymentStatus
from apps.patients.permissions import get_active_employee_for_hospital
from apps.clinic.permissions import get_hospital_id_from_request


class IsPlatformSuperAdmin(permissions.BasePermission):
    """
    Platform Super Admin permission.
    Strictly requires authenticated user with `is_superuser == True`.
    Does not rely on `is_staff` alone.
    """
    message = "Only Platform Super Administrators can access this endpoint."

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_active
            and request.user.is_superuser
        )


class IsHospitalAdminUser(permissions.BasePermission):
    """
    Hospital Admin permission.
    Requires an authenticated user who holds an active, approved
    employment contract with role `hospital_admin` for the target hospital.
    """
    message = "You must be an active, approved Hospital Administrator for this hospital."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated or not request.user.is_active:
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

        if employee.role != EmployeeRole.HOSPITAL_ADMIN:
            self.message = "Only Hospital Administrators can manage hospital profile settings."
            return False

        return True

    def has_object_permission(self, request, view, obj):
        if not request.user or not request.user.is_authenticated or not request.user.is_active:
            return False

        if request.user.is_superuser:
            return True

        hospital_id = getattr(obj, "id", None) or getattr(obj, "hospital_id", None)
        if not hospital_id:
            return False

        employee = get_active_employee_for_hospital(request.user, str(hospital_id))
        if not employee or employee.role != EmployeeRole.HOSPITAL_ADMIN:
            return False

        request.active_employee = employee
        return True
