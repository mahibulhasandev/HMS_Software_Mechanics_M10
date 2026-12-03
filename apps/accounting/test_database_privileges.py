from django.db import connection
from django.test import TestCase


class AccountingDatabasePrivilegeTests(TestCase):
    """Verify the restricted PostgreSQL role used by accounting middleware."""

    def test_hms_app_role_has_no_login_or_elevated_attributes(self):
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    rolsuper,
                    rolinherit,
                    rolcreatedb,
                    rolcreaterole,
                    rolcanlogin,
                    rolreplication,
                    rolbypassrls
                FROM pg_catalog.pg_roles
                WHERE rolname = %s
                """,
                ["hms_app"],
            )
            role = cursor.fetchone()

        self.assertIsNotNone(role, "hms_app role must be provisioned before migrations")
        self.assertEqual(
            role,
            (False, True, False, False, False, False, False),
        )

    def test_hms_app_has_schema_usage(self):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT has_schema_privilege(%s, %s, %s)",
                ["hms_app", "public", "USAGE"],
            )
            self.assertTrue(cursor.fetchone()[0])

    def test_hms_app_has_only_required_table_privileges(self):
        expected = {
            "accounts": (True, True, True, False),
            "income_categories": (True, True, False, False),
            "expense_categories": (True, True, False, False),
            "invoices": (True, True, True, False),
            "invoice_items": (True, True, False, False),
            "payments": (True, True, True, False),
            "expenses": (True, True, True, False),
            "transactions": (True, True, False, False),
            "accounting_memberships": (True, False, False, False),
        }

        with connection.cursor() as cursor:
            for table, privileges in expected.items():
                cursor.execute(
                    """
                    SELECT
                        has_table_privilege(%s, %s, 'SELECT'),
                        has_table_privilege(%s, %s, 'INSERT'),
                        has_table_privilege(%s, %s, 'UPDATE'),
                        has_table_privilege(%s, %s, 'DELETE')
                    """,
                    [
                        "hms_app", f"public.{table}",
                        "hms_app", f"public.{table}",
                        "hms_app", f"public.{table}",
                        "hms_app", f"public.{table}",
                    ],
                )
                actual = cursor.fetchone()
                with self.subTest(table=table):
                    self.assertEqual(actual, privileges)
