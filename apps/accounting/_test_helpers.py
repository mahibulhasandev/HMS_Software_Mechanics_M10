from django.apps import apps
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.accounting.models import AccountingMembership


def create_test_user(*args, **kwargs):
    """
    Create a test user compatible with both auth.User
    and the custom core.User model.
    """

    User = get_user_model()
    kwargs = dict(kwargs)

    if User.USERNAME_FIELD == "username":
        if not args and "username" not in kwargs:
            email = kwargs.get("email")

            if not email:
                raise ValueError(
                    "An email is required for test user creation."
                )

            kwargs["username"] = email

    return User.objects.create_user(*args, **kwargs)


def create_test_membership(**fields):
    """Explicitly provision the matching Core fixture when Core is installed."""
    membership = AccountingMembership.objects.create(**fields)
    if apps.is_installed("apps.core"):
        Employee = apps.get_model("core", "Employee")
        roles = {
            "admin": "hospital_admin",
            "accountant": "accountant",
            "staff": "general_staff",
        }
        Employee.objects.create(
            user_id=membership.user_id,
            hospital_id=membership.hospital_id,
            employee_id=f"ACCT-TEST-{membership.pk}",
            designation="Accounting test fixture",
            role=roles[membership.role],
            employment_status="active",
            approval_status="approved",
            approved_at=timezone.now(),
        )
    return membership


def set_test_membership_role(*, user, role):
    """Keep both test identity records consistent when changing fixture roles."""
    membership = AccountingMembership.objects.get(user=user)
    AccountingMembership.objects.filter(pk=membership.pk).update(role=role)
    if apps.is_installed("apps.core"):
        Employee = apps.get_model("core", "Employee")
        roles = {
            "admin": "hospital_admin",
            "accountant": "accountant",
            "staff": "general_staff",
        }
        updated = Employee.objects.filter(
            user_id=membership.user_id,
            hospital_id=membership.hospital_id,
        ).update(role=roles[role])
        if updated != 1:
            raise AssertionError("Expected one matching test Employee.")
