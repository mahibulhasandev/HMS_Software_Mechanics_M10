import uuid
from rest_framework import permissions
from rest_framework.exceptions import ValidationError
from apps.core.models import Employee, EmployeeRole, ApprovalStatus, EmploymentStatus
from apps.hospitals.models import Hospital


def _parse_hospital_uuid(value):
    try:
        return str(uuid.UUID(str(value).strip()))
    except (ValueError, TypeError, AttributeError):
        return None


def has_inactive_hospital_membership(user, hospital_id=None):
    """
    Returns True if the user holds an approved, active Employee record whose
    hospital is currently suspended or inactive.
    """
    if not user or not user.is_authenticated:
        return False

    qs = Employee.objects.filter(
        user=user,
        approval_status=ApprovalStatus.APPROVED,
        employment_status=EmploymentStatus.ACTIVE,
    ).exclude(hospital__status=Hospital.Status.ACTIVE)

    if hospital_id is not None:
        parsed_id = _parse_hospital_uuid(hospital_id)
        if not parsed_id:
            return False
        qs = qs.filter(hospital_id=parsed_id)

    return qs.exists()


def get_active_employee_for_hospital(user, hospital_id):
    """
    Resolves the authenticated user's Employee profile for the specified hospital.
    Must be active and approved, and belong to an active hospital.
    """
    if not user or not user.is_authenticated or not hospital_id:
        return None

    parsed_id = _parse_hospital_uuid(hospital_id)
    if not parsed_id:
        return None

    return Employee.objects.filter(
        user=user,
        hospital_id=parsed_id,
        hospital__status=Hospital.Status.ACTIVE,
        approval_status=ApprovalStatus.APPROVED,
        employment_status=EmploymentStatus.ACTIVE,
    ).first()


class IsHospitalStaff(permissions.BasePermission):
    """
    Grants access only if the authenticated user holds an active, approved
    employment contract in the requested hospital context.
    """

    message = "You do not have active, approved staff access for this hospital."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False

        # Superusers bypass tenant employee checks for platform administration
        if request.user.is_superuser:
            return True

        hospital_id = (
            request.headers.get("X-Hospital-ID")
            or request.query_params.get("hospital")
            or getattr(view, "hospital_id", None)
        )

        if not hospital_id:
            # Check if user has at least one active employment in an active hospital
            has_active = Employee.objects.filter(
                user=request.user,
                hospital__status=Hospital.Status.ACTIVE,
                approval_status=ApprovalStatus.APPROVED,
                employment_status=EmploymentStatus.ACTIVE,
            ).exists()
            if not has_active and has_inactive_hospital_membership(request.user):
                self.message = "Your hospital is currently suspended or inactive."
            return has_active

        parsed_hospital_id = _parse_hospital_uuid(hospital_id)
        if not parsed_hospital_id:
            raise ValidationError({"hospital": "Invalid hospital UUID."})

        employee = get_active_employee_for_hospital(request.user, parsed_hospital_id)
        if employee:
            request.active_employee = employee
            return True
        if has_inactive_hospital_membership(request.user, parsed_hospital_id):
            self.message = "This hospital is currently suspended or inactive."
        return False


class IsHospitalAdmin(permissions.BasePermission):
    """
    Grants access only to verified Hospital Administrators within the target hospital.
    """

    message = "Only an authorized Hospital Administrator can perform this action."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False

        if request.user.is_superuser:
            return True

        hospital_id = (
            request.headers.get("X-Hospital-ID")
            or request.query_params.get("hospital")
            or getattr(view, "hospital_id", None)
        )

        if not hospital_id:
            # If no hospital specified, check if user is admin in any active hospital
            has_admin = Employee.objects.filter(
                user=request.user,
                hospital__status=Hospital.Status.ACTIVE,
                role=EmployeeRole.HOSPITAL_ADMIN,
                approval_status=ApprovalStatus.APPROVED,
                employment_status=EmploymentStatus.ACTIVE,
            ).exists()
            if not has_admin and has_inactive_hospital_membership(request.user):
                self.message = "Your hospital is currently suspended or inactive."
            return has_admin

        parsed_hospital_id = _parse_hospital_uuid(hospital_id)
        if not parsed_hospital_id:
            raise ValidationError({"hospital": "Invalid hospital UUID."})

        admin_emp = Employee.objects.filter(
            user=request.user,
            hospital_id=parsed_hospital_id,
            hospital__status=Hospital.Status.ACTIVE,
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        ).first()

        if admin_emp:
            request.active_employee = admin_emp
            return True
        if has_inactive_hospital_membership(request.user, parsed_hospital_id):
            self.message = "This hospital is currently suspended or inactive."
        return False

    def has_object_permission(self, request, view, obj):
        if not request.user or not request.user.is_authenticated:
            return False

        if request.user.is_superuser:
            return True

        hospital_id = getattr(obj, "hospital_id", None)
        if not hospital_id:
            return False

        return Employee.objects.filter(
            user=request.user,
            hospital_id=hospital_id,
            hospital__status=Hospital.Status.ACTIVE,
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        ).exists()


class IsHospitalAdminOrReadOnlyStaff(permissions.BasePermission):
    """
    Hospital-scoped permission:
    - SAFE_METHODS (GET, HEAD, OPTIONS): Requires IsHospitalStaff (approved staff in the hospital).
    - Unsafe methods (POST, PUT, PATCH, DELETE): Requires IsHospitalAdmin (hospital admin in the hospital).
    """

    message = "You do not have permission to perform this action. Administrator privileges required for modifications."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False

        if request.user.is_superuser:
            return True

        if request.method in permissions.SAFE_METHODS:
            return IsHospitalStaff().has_permission(request, view)
        return IsHospitalAdmin().has_permission(request, view)

    def has_object_permission(self, request, view, obj):
        if not request.user or not request.user.is_authenticated:
            return False

        if request.user.is_superuser:
            return True

        hospital_id = getattr(obj, "hospital_id", None)
        if not hospital_id:
            return False

        if request.method in permissions.SAFE_METHODS:
            return Employee.objects.filter(
                user=request.user,
                hospital_id=hospital_id,
                hospital__status=Hospital.Status.ACTIVE,
                approval_status=ApprovalStatus.APPROVED,
                employment_status=EmploymentStatus.ACTIVE,
            ).exists()

        return Employee.objects.filter(
            user=request.user,
            hospital_id=hospital_id,
            hospital__status=Hospital.Status.ACTIVE,
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        ).exists()




class HasRolePermission(permissions.BasePermission):
    """
    Factory-style permission checking against specific allowed employee roles.
    """

    allowed_roles = []

    def __init__(self, allowed_roles=None):
        if allowed_roles:
            self.allowed_roles = allowed_roles

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False

        if request.user.is_superuser:
            return True

        hospital_id = (
            request.headers.get("X-Hospital-ID")
            or request.query_params.get("hospital")
            or getattr(view, "hospital_id", None)
        )
        if not hospital_id:
            return False

        parsed_hospital_id = _parse_hospital_uuid(hospital_id)
        if not parsed_hospital_id:
            raise ValidationError({"hospital": "Invalid hospital UUID."})

        roles = getattr(view, "allowed_roles", self.allowed_roles)

        emp = Employee.objects.filter(
            user=request.user,
            hospital_id=parsed_hospital_id,
            hospital__status=Hospital.Status.ACTIVE,
            role__in=roles,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        ).first()

        return emp is not None
