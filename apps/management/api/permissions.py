
import uuid

from rest_framework.permissions import BasePermission

from apps.core.models import EmployeeRole
from apps.patients.permissions import get_active_employee_for_hospital


def get_management_hospital_id(request):
    """Resolve hospital context from the request header or query parameter."""
    raw_id = (
        request.headers.get("X-Hospital-ID")
        or request.query_params.get("hospital")
    )

    if not raw_id:
        return None

    try:
        return uuid.UUID(str(raw_id))
    except (ValueError, TypeError, AttributeError):
        return None


class IsHospitalManagementAdmin(BasePermission):
    """
    Allow only authenticated platform superusers or active,
    approved Hospital Admin employees for the selected hospital.
    """

    message = "Active, approved Hospital Admin access is required."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False

        hospital_id = get_management_hospital_id(request)

        if not hospital_id:
            self.message = "Provide a valid X-Hospital-ID header."
            return False

        request.management_hospital_id = hospital_id

        if request.user.is_superuser:
            return True

        employee = get_active_employee_for_hospital(
            request.user,
            str(hospital_id),
        )

        if not employee:
            return False

        if employee.role != EmployeeRole.HOSPITAL_ADMIN:
            self.message = "Only Hospital Admin can manage hospital assets."
            return False

        request.active_employee = employee
        return True

    def has_object_permission(self, request, view, obj):
        if not request.user or not request.user.is_authenticated:
            return False

        object_hospital_id = getattr(obj, "hospital_id", None)

        if not object_hospital_id:
            return False

        if str(object_hospital_id) != str(
            getattr(request, "management_hospital_id", None)
        ):
            return False

        return True
