from unittest import skipUnless

from django.apps import apps
from django.db import connection
from django.http import JsonResponse
from django.test import RequestFactory, TestCase

from apps.accounting._test_helpers import (
    create_test_membership,
    create_test_user,
    set_test_membership_role,
)
from apps.accounting.middleware import AccountingHospitalContextMiddleware
from apps.accounting.models import AccountingMembership
from apps.hospitals.models import Hospital


class AccessFixture:
    def setUp(self):
        self.hospital = self.make_hospital("A")
        self.user = create_test_user(
            email="core-accounting@example.test",
            password="test-password-only",
        )
        self.membership = create_test_membership(
            user=self.user,
            hospital=self.hospital,
            role="accountant",
        )

    def make_hospital(self, code):
        return Hospital.objects.create(
            name=f"Integration Hospital {code}",
            registration_number=f"ACCT-INTEGRATION-{code}",
            address="Test address",
            phone="01700000000",
            email=f"hospital-{code}@example.test",
        )

    def assert_access(self, expected):
        request = RequestFactory().get("/api/accounting/ledger/security-test/")
        request.user = self.user
        invoked = []

        def handler(req):
            invoked.append(True)
            self.assertEqual(req.accounting_hospital_id, self.hospital.pk)
            self.assertEqual(req.accounting_actor_uuid, self.membership.actor_uuid)
            with connection.cursor() as cursor:
                cursor.execute("SELECT current_user")
                self.assertEqual(cursor.fetchone()[0], "hms_app")
            return JsonResponse({"ok": True})

        with connection.cursor() as cursor:
            cursor.execute("SELECT current_user")
            original_role = cursor.fetchone()[0]
        response = AccountingHospitalContextMiddleware(handler)(request)
        self.assertEqual(response.status_code, expected)
        self.assertEqual(bool(invoked), expected == 200)
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_user")
            self.assertEqual(cursor.fetchone()[0], original_role)


class AccountingHospitalStatusTests(AccessFixture, TestCase):
    def test_active_hospital_allowed(self):
        self.assert_access(200)

    def test_inactive_or_suspended_hospital_denied(self):
        for status in ("inactive", "suspended"):
            with self.subTest(status=status):
                Hospital.objects.filter(pk=self.hospital.pk).update(status=status)
                self.assert_access(403)

    def test_invalid_membership_role_denied(self):
        AccountingMembership.objects.filter(pk=self.membership.pk).update(
            role="invalid"
        )
        self.assert_access(403)


@skipUnless(apps.is_installed("apps.core"), "Requires Core app")
class AccountingCoreEmployeeTests(AccessFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.Employee = apps.get_model("core", "Employee")
        self.employee = self.Employee.objects.get(
            user=self.user, hospital=self.hospital,
        )

    def change_employee(self, **fields):
        self.Employee.objects.filter(pk=self.employee.pk).update(**fields)

    def test_approved_active_accountant_allowed(self):
        self.assert_access(200)

    def test_missing_employee_denied(self):
        self.employee.delete()
        self.assert_access(403)

    def test_unapproved_employee_denied(self):
        for status in ("pending", "rejected"):
            with self.subTest(status=status):
                self.change_employee(approval_status=status)
                self.assert_access(403)

    def test_non_active_employment_denied(self):
        for status in ("on_leave", "suspended", "resigned", "terminated"):
            with self.subTest(status=status):
                self.change_employee(employment_status=status)
                self.assert_access(403)

    def test_employee_from_other_hospital_denied(self):
        self.change_employee(hospital_id=self.make_hospital("B").pk)
        self.assert_access(403)

    def test_core_role_demotion_denied(self):
        self.change_employee(role="doctor")
        self.assert_access(403)

    def test_accountant_cannot_use_admin_membership(self):
        AccountingMembership.objects.filter(pk=self.membership.pk).update(role="admin")
        self.assert_access(403)

    def test_explicit_admin_membership_allowed_for_hospital_admin(self):
        set_test_membership_role(user=self.user, role="admin")
        self.assert_access(200)

    def test_explicit_staff_membership_allowed_for_general_staff(self):
        set_test_membership_role(user=self.user, role="staff")
        self.assert_access(200)

    def test_core_role_does_not_grant_missing_accounting_membership(self):
        self.membership.delete()
        self.assert_access(403)
