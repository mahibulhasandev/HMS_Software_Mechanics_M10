from django.apps import apps

from apps.hospitals.models import Hospital

from .models import AccountingMembership


# Core roles restrict an existing Accounting grant; they never create one.
CORE_ROLES = {
    AccountingMembership.Role.ADMIN: {"hospital_admin"},
    AccountingMembership.Role.ACCOUNTANT: {"accountant"},
    AccountingMembership.Role.STAFF: {
        "general_staff", "accountant", "hospital_admin",
    },
}


def membership_is_authorized(membership):
    """Check the membership against the shared identity/tenant records.

    Called with the normal database identity, not the restricted accounting
    role. Only existence checks for this membership are performed.
    """
    allowed_roles = CORE_ROLES.get(membership.role)
    if not membership.is_active or not allowed_roles:
        return False

    if not Hospital.objects.filter(
        pk=membership.hospital_id,
        status=Hospital.Status.ACTIVE,
    ).exists():
        return False

    # Preserve the existing standalone auth.User development configuration.
    # Integrated deployments must install Core; no fallback is used when it
    # is installed but the employee is missing, inactive or unapproved.
    if not apps.is_installed("apps.core"):
        return True

    Employee = apps.get_model("core", "Employee")
    return Employee.objects.filter(
        user_id=membership.user_id,
        hospital_id=membership.hospital_id,
        approval_status="approved",
        employment_status="active",
        role__in=allowed_roles,
    ).exists()
