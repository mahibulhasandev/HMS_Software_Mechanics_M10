"""
Doctor-specific permission classes.

Design contract
---------------
- Anonymous requests are always rejected.
- The tenant hospital is resolved from ``X-Hospital-ID`` header, then
  ``hospital`` query param, then request body field (UUID-validated).
- For non-superusers, Employee membership in the EXACT resolved hospital
  is verified (active + approved) before any access is granted.
  An employee of Hospital A cannot access Hospital B by spoofing the header.
- SAFE_METHODS (GET, HEAD, OPTIONS): any active, approved employee of
  the resolved hospital may read.
- Unsafe methods (POST, PUT, PATCH, DELETE): only an active, approved
  employee with role == hospital_admin of the resolved hospital.
- Object-level: verifies the Doctor object's hospital_id matches the
  employee's verified hospital — prevents cross-hospital retrieve/update/delete.
- Platform superusers bypass employee checks BUT still require a valid
  tenant context (X-Hospital-ID or equivalent) for all Doctor operations.
  Without a resolvable hospital ID, superusers also receive 400/403.
"""

import uuid

from rest_framework import permissions

from apps.patients.permissions import get_active_employee_for_hospital
from apps.core.models import EmployeeRole


# ---------------------------------------------------------------------------
# Internal helper
# ---------------------------------------------------------------------------

def _resolve_hospital_id(request, view=None):
    """
    Returns a UUID-validated hospital ID string from the request, or None.
    Priority: X-Hospital-ID header > hospital query param > body field > view attr.
    """
    headers = getattr(request, "headers", {})
    query_params = getattr(request, "query_params", getattr(request, "GET", {}))
    raw_data = getattr(request, "data", None)

    raw = (
        headers.get("X-Hospital-ID")
        or query_params.get("hospital")
        or (raw_data.get("hospital") if isinstance(raw_data, dict) else None)
        or getattr(view, "hospital_id", None)
    )
    if not raw:
        return None
    try:
        return str(uuid.UUID(str(raw)))
    except (ValueError, TypeError, AttributeError):
        return None


# ---------------------------------------------------------------------------
# Main permission
# ---------------------------------------------------------------------------

class IsDoctorTenantPermission(permissions.BasePermission):
    """
    Tenant-scoped permission for the Doctor ViewSet.

    has_permission contract
    -----------------------
    - Unauthenticated  → False
    - No resolvable hospital ID → False (403) for everyone including superusers
    - Superuser + valid hospital ID → True (full access; queryset still scoped
      to the specified hospital in the view's get_queryset)
    - Non-superuser: requires active + approved Employee in the exact resolved
      hospital; role must be staff for reads, hospital_admin for writes.

    has_object_permission contract
    -------------------------------
    - Superuser → True
    - Non-superuser: the Doctor's hospital_id must equal the verified employee's
      hospital_id (already attached as request.active_employee during
      has_permission).
    """

    message = "You do not have authorized access for this hospital."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            self.message = "Authentication credentials were not provided."
            return False

        hospital_id = _resolve_hospital_id(request, view)
        if not hospital_id:
            self.message = (
                "A valid hospital context (X-Hospital-ID header) is required "
                "for all Doctor API operations."
            )
            return False

        # Superusers bypass employee checks but still need a valid hospital ID
        # (checked above). Attach resolved ID for use in get_queryset().
        if request.user.is_superuser:
            request.resolved_hospital_id = hospital_id
            return True

        # Verify the user has an active, approved Employee in THAT hospital.
        employee = get_active_employee_for_hospital(request.user, hospital_id)
        if not employee:
            self.message = (
                "You do not have an active, approved employee membership "
                "in the requested hospital."
            )
            return False

        # Attach for downstream use in views and object-level checks.
        request.active_employee = employee
        request.resolved_hospital_id = hospital_id

        # Role gate
        if request.method in permissions.SAFE_METHODS:
            # Any staff role may read
            return True

        # Writes: Hospital Admin only
        if employee.role != EmployeeRole.HOSPITAL_ADMIN:
            self.message = (
                "Only Hospital Administrators may create, update or delete doctors."
            )
            return False

        return True

    def has_object_permission(self, request, view, obj):
        if not request.user or not request.user.is_authenticated:
            return False

        if request.user.is_superuser:
            return True

        # Verify the Doctor belongs to the same hospital the employee was
        # verified for during has_permission().
        employee = getattr(request, "active_employee", None)
        if not employee:
            return False

        obj_hospital_id = getattr(obj, "hospital_id", None)
        if obj_hospital_id is None:
            return False

        if str(obj_hospital_id) != str(employee.hospital_id):
            self.message = "You do not have access to doctors in another hospital."
            return False

        # Role gate for unsafe methods at object level
        if request.method in permissions.SAFE_METHODS:
            return True

        return employee.role == EmployeeRole.HOSPITAL_ADMIN
