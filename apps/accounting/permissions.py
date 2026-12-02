import uuid
from rest_framework import permissions

from apps.core.models import EmployeeRole
from apps.patients.permissions import get_active_employee_for_hospital


def get_hospital_id_from_request(request, view=None):
    """
    Extracts and validates a hospital UUID from X-Hospital-ID header
    or hospital/hospital_id query parameters. Never trusts unvalidated body hospital_id.
    """
    query_params = getattr(request, "query_params", getattr(request, "GET", {}))
    headers = getattr(request, "headers", {})

    raw_hospital_id = (
        headers.get("X-Hospital-ID")
        or query_params.get("hospital")
        or query_params.get("hospital_id")
        or getattr(view, "hospital_id", None)
    )
    if not raw_hospital_id:
        return None

    try:
        return str(uuid.UUID(str(raw_hospital_id)))
    except (ValueError, TypeError, AttributeError):
        return None


class IsAccountingStaff(permissions.BasePermission):
    """
    Authorizes Accounting API access:
    - Requires authenticated user.
    - Requires valid hospital UUID via X-Hospital-ID (or query param).
    - Superusers are authorized for the requested hospital context.
    - Non-superusers must hold an ACTIVE, APPROVED Employee profile in that hospital
      with role in {accountant, hospital_admin}.
    """

    allowed_roles = {EmployeeRole.ACCOUNTANT, EmployeeRole.HOSPITAL_ADMIN}
    message = "You do not have active, approved Accounting access for this hospital."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False

        hospital_id = get_hospital_id_from_request(request, view)
        if not hospital_id:
            self.message = "Hospital context (X-Hospital-ID header or hospital parameter) is required."
            return False

        request.hospital_id = hospital_id

        if request.user.is_superuser:
            request.active_employee = get_active_employee_for_hospital(request.user, hospital_id)
            return True

        employee = get_active_employee_for_hospital(request.user, hospital_id)
        if not employee:
            self.message = "You do not have active, approved employee access for this hospital."
            return False

        if employee.role not in self.allowed_roles:
            self.message = f"Role '{employee.role}' is not authorized for Accounting operations."
            return False

        request.active_employee = employee
        return True
