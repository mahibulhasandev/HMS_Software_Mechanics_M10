import uuid
from rest_framework import permissions
from rest_framework.exceptions import ValidationError
from django.apps import apps


def get_employee_model_and_enums():
    """
    Dynamically loads the Employee model and enums from apps.core if registered in INSTALLED_APPS.
    Returns (Employee, EmployeeRole, ApprovalStatus, EmploymentStatus) or (None, None, None, None).
    """
    if apps.is_installed("core") or apps.is_installed("apps.core"):
        try:
            Employee = apps.get_model("core", "Employee")
            from apps.core.models import EmployeeRole, ApprovalStatus, EmploymentStatus
            return Employee, EmployeeRole, ApprovalStatus, EmploymentStatus
        except (LookupError, ImportError):
            pass
    return None, None, None, None


def has_inactive_hospital_membership(user, hospital_id=None):
    """
    Returns True if the user has an approved, active Employee record whose
    hospital is currently suspended or inactive.
    """
    if not user or not user.is_authenticated:
        return False

    Employee, _, ApprovalStatus, EmploymentStatus = get_employee_model_and_enums()
    if not Employee:
        return False

    qs = Employee.objects.filter(
        user=user,
        approval_status=ApprovalStatus.APPROVED,
        employment_status=EmploymentStatus.ACTIVE,
    ).exclude(hospital__status="active")

    if hospital_id is not None:
        try:
            hospital_id = str(uuid.UUID(str(hospital_id).strip()))
        except (ValueError, TypeError, AttributeError):
            return False
        qs = qs.filter(hospital_id=hospital_id)

    return qs.exists()


def get_active_employee_for_hospital(user, hospital_id):
    """
    Resolves the authenticated user's Employee membership for the given hospital.
    Must be active and approved, and belong to an active hospital.
    Returns None if invalid, unauthorized, or core is not installed.
    """
    if not user or not user.is_authenticated or not hospital_id:
        return None

    try:
        hospital_id = str(uuid.UUID(str(hospital_id).strip()))
    except (ValueError, TypeError, AttributeError):
        return None

    Employee, EmployeeRole, ApprovalStatus, EmploymentStatus = get_employee_model_and_enums()
    if not Employee:
        return None

    return Employee.objects.filter(
        user=user,
        hospital_id=hospital_id,
        hospital__status="active",
        approval_status=ApprovalStatus.APPROVED,
        employment_status=EmploymentStatus.ACTIVE,
    ).first()


class IsHospitalStaffForPatient(permissions.BasePermission):
    """
    RBAC permission for Patient and PatientVisit endpoints:
    - Rejects unauthenticated requests.
    - Superusers are granted platform administrative access.
    - If core is installed:
        * Resolves the hospital context from header 'X-Hospital-ID', query parameter 'hospital',
          or request data 'hospital'.
        * Validates that the user has an ACTIVE and APPROVED Employee record in that hospital.
        * Enforces role-based permissions:
            - SAFE_METHODS (GET, HEAD, OPTIONS): Hospital Admin, Doctor, Nurse, Receptionist.
            - POST (create): Hospital Admin, Doctor, Nurse, Receptionist.
            - PUT / PATCH: Hospital Admin, Doctor, Nurse, Receptionist (for Patient) or Admin/Doctor/Nurse (for Visit).
            - DELETE: Strictly Hospital Admin.
            - Other roles (e.g. Accountant, Lab Tech, General Staff): Denied.
    - If core is not installed (e.g. legacy/default settings):
        * Falls back safely to requiring an authenticated staff user or superuser.
    """

    message = "You do not have authorized, active staff access for this hospital."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False

        if request.user.is_superuser:
            return True

        Employee, EmployeeRole, ApprovalStatus, EmploymentStatus = get_employee_model_and_enums()
        if not Employee:
            # Fallback if core app is not in INSTALLED_APPS
            return request.user.is_staff

        patient_read_roles = {
            EmployeeRole.HOSPITAL_ADMIN,
            EmployeeRole.DOCTOR,
            EmployeeRole.NURSE,
            EmployeeRole.RECEPTIONIST,
        }
        patient_visit_read_roles = patient_read_roles | {EmployeeRole.ACCOUNTANT}
        patient_create_roles = {
            EmployeeRole.HOSPITAL_ADMIN,
            EmployeeRole.DOCTOR,
            EmployeeRole.NURSE,
            EmployeeRole.RECEPTIONIST,
        }
        patient_visit_update_roles = {
            EmployeeRole.HOSPITAL_ADMIN,
            EmployeeRole.DOCTOR,
            EmployeeRole.NURSE,
        }
        patient_delete_roles = {
            EmployeeRole.HOSPITAL_ADMIN,
        }

        is_visit = "visit" in getattr(view, "basename", "") or "PatientVisit" in view.__class__.__name__

        # Extract hospital ID from header, query param, and request data; reject conflicts
        header_hid = request.headers.get("X-Hospital-ID")
        query_hid = request.query_params.get("hospital")
        body_hid = request.data.get("hospital") if isinstance(request.data, dict) else None
        provided = [
            str(v).strip()
            for v in (header_hid, query_hid, body_hid)
            if v not in (None, "") and str(v).strip()
        ]
        if len(set(provided)) > 1:
            raise ValidationError({
                "hospital": "Conflicting hospital identifiers provided across header, query, or payload."
            })
        hospital_id = provided[0] if provided else None

        if hospital_id:
            try:
                hospital_id = str(uuid.UUID(str(hospital_id).strip()))
            except (ValueError, TypeError, AttributeError):
                raise ValidationError({"hospital": "Invalid hospital UUID."})

        if not hospital_id:
            # If no hospital context provided, check if user has at least one active approved employment in an active hospital
            read_roles = patient_visit_read_roles if is_visit else patient_read_roles
            allowed_roles = read_roles if request.method in permissions.SAFE_METHODS else patient_create_roles
            has_active = Employee.objects.filter(
                user=request.user,
                hospital__status="active",
                role__in=allowed_roles,
                approval_status=ApprovalStatus.APPROVED,
                employment_status=EmploymentStatus.ACTIVE,
            ).exists()
            if not has_active and has_inactive_hospital_membership(request.user):
                self.message = "Your hospital is currently suspended or inactive."
            return has_active

        # Validate employee membership in the specific hospital
        employee = get_active_employee_for_hospital(request.user, hospital_id)
        if not employee:
            if has_inactive_hospital_membership(request.user, hospital_id):
                self.message = "This hospital is currently suspended or inactive."
            return False

        # Attach active employee to request for view usage
        request.active_employee = employee

        if request.method in permissions.SAFE_METHODS:
            return employee.role in (patient_visit_read_roles if is_visit else patient_read_roles)
        elif request.method == "POST":
            return employee.role in patient_create_roles
        elif request.method in ("PUT", "PATCH"):
            if is_visit:
                return employee.role in patient_visit_update_roles
            return employee.role in patient_create_roles
        elif request.method == "DELETE":
            return employee.role in patient_delete_roles

        return False

    def has_object_permission(self, request, view, obj):
        if not request.user or not request.user.is_authenticated:
            return False

        if request.user.is_superuser:
            return True

        hospital_id = getattr(obj, "hospital_id", None)
        if not hospital_id:
            return False

        Employee, EmployeeRole, ApprovalStatus, EmploymentStatus = get_employee_model_and_enums()
        if not Employee:
            return request.user.is_staff

        employee = get_active_employee_for_hospital(request.user, hospital_id)
        if not employee:
            return False

        patient_read_roles = {
            EmployeeRole.HOSPITAL_ADMIN,
            EmployeeRole.DOCTOR,
            EmployeeRole.NURSE,
            EmployeeRole.RECEPTIONIST,
        }
        patient_visit_read_roles = patient_read_roles | {EmployeeRole.ACCOUNTANT}
        patient_update_roles = {
            EmployeeRole.HOSPITAL_ADMIN,
            EmployeeRole.DOCTOR,
            EmployeeRole.NURSE,
            EmployeeRole.RECEPTIONIST,
        }
        patient_visit_update_roles = {
            EmployeeRole.HOSPITAL_ADMIN,
            EmployeeRole.DOCTOR,
            EmployeeRole.NURSE,
        }
        patient_delete_roles = {
            EmployeeRole.HOSPITAL_ADMIN,
        }

        is_visit = "visit" in getattr(view, "basename", "") or "PatientVisit" in view.__class__.__name__

        if request.method in permissions.SAFE_METHODS:
            return employee.role in (patient_visit_read_roles if is_visit else patient_read_roles)
        elif request.method in ("PUT", "PATCH"):
            if is_visit:
                return employee.role in patient_visit_update_roles
            return employee.role in patient_update_roles
        elif request.method == "DELETE":
            return employee.role in patient_delete_roles

        return False


class CanCheckoutPatientVisit(permissions.BasePermission):
    """
    Strictly restricts PatientVisit clinic checkout to active, approved
    Receptionist or Hospital Admin employees of the visit's hospital (or superusers
    with matching X-Hospital-ID context). Fails closed if Employee RBAC is unavailable.
    """

    message = "Only an authorized Receptionist or Hospital Admin of this hospital can perform checkout."

    @staticmethod
    def _extract_hospital_uuid(request):
        raw = (
            request.headers.get("X-Hospital-ID")
            or request.query_params.get("hospital")
        )
        if not raw:
            return None
        try:
            return str(uuid.UUID(str(raw)))
        except (ValueError, TypeError, AttributeError):
            return None

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False

        hospital_id = self._extract_hospital_uuid(request)
        if not hospital_id:
            self.message = "Valid hospital context (X-Hospital-ID) is required for checkout."
            return False

        if request.user.is_superuser:
            return True

        Employee, EmployeeRole, _, _ = get_employee_model_and_enums()
        if not Employee:
            return False

        employee = get_active_employee_for_hospital(request.user, hospital_id)
        if not employee or employee.role not in {
            EmployeeRole.RECEPTIONIST,
            EmployeeRole.HOSPITAL_ADMIN,
        }:
            return False

        request.active_employee = employee
        return True

    def has_object_permission(self, request, view, obj):
        if not request.user or not request.user.is_authenticated:
            return False

        hospital_id = self._extract_hospital_uuid(request)
        if not hospital_id or hospital_id != str(obj.hospital_id):
            self.message = "Valid matching hospital context (X-Hospital-ID) is required for checkout."
            return False

        if request.user.is_superuser:
            return True

        Employee, EmployeeRole, _, _ = get_employee_model_and_enums()
        if not Employee:
            return False

        employee = get_active_employee_for_hospital(request.user, obj.hospital_id)
        if not employee or employee.role not in {
            EmployeeRole.RECEPTIONIST,
            EmployeeRole.HOSPITAL_ADMIN,
        }:
            return False

        request.active_employee = employee
        return True
