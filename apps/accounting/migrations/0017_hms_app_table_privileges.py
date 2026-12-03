from django.db import migrations


FORWARD_SQL = """
-- The hms_app role is provisioned once per PostgreSQL cluster by
-- scripts/bootstrap_hms_app_role.sql. Keep database-scoped grants here.

GRANT USAGE ON SCHEMA public TO hms_app;

-- Accounts are read, created, and have balances updated by posting flows.
GRANT SELECT, INSERT, UPDATE
ON TABLE public.accounts
TO hms_app;

-- Category endpoints currently support listing and creation, not mutation.
GRANT SELECT, INSERT
ON TABLE public.income_categories, public.expense_categories
TO hms_app;

-- Invoice lifecycle and payment flows update invoice totals/status.
GRANT SELECT, INSERT, UPDATE
ON TABLE public.invoices
TO hms_app;

-- Invoice items are created and read; existing items are not directly edited.
GRANT SELECT, INSERT
ON TABLE public.invoice_items
TO hms_app;

-- Payment and expense lifecycle operations create and update unposted records.
GRANT SELECT, INSERT, UPDATE
ON TABLE public.payments, public.expenses
TO hms_app;

-- The ledger is append-only: never grant UPDATE or DELETE on transactions.
GRANT SELECT, INSERT
ON TABLE public.transactions
TO hms_app;

-- Middleware resolves only the current user's active membership.
-- Membership writes must be performed by a privileged provisioning path.
GRANT SELECT
ON TABLE public.accounting_memberships
TO hms_app;
"""


REVERSE_SQL = """
REVOKE SELECT
ON TABLE public.accounting_memberships
FROM hms_app;

REVOKE SELECT, INSERT
ON TABLE public.transactions
FROM hms_app;

REVOKE SELECT, INSERT, UPDATE
ON TABLE public.payments, public.expenses
FROM hms_app;

REVOKE SELECT, INSERT
ON TABLE public.invoice_items
FROM hms_app;

REVOKE SELECT, INSERT, UPDATE
ON TABLE public.invoices
FROM hms_app;

REVOKE SELECT, INSERT
ON TABLE public.income_categories, public.expense_categories
FROM hms_app;

REVOKE SELECT, INSERT, UPDATE
ON TABLE public.accounts
FROM hms_app;

REVOKE USAGE
ON SCHEMA public
FROM hms_app;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("accounting", "0016_membership_rls_type_compatibility"),
    ]

    operations = [
        migrations.RunSQL(
            sql=FORWARD_SQL,
            reverse_sql=REVERSE_SQL,
        ),
    ]
