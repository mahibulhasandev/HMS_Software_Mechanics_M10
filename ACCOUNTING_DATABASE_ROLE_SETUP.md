# Accounting database-role patch

This patch adds the missing database-scoped privileges for `hms_app` and a test that verifies the intended least-privilege matrix.

## Files

- `scripts/bootstrap_hms_app_role.sql`: provisions/hardens the cluster-wide PostgreSQL role. Run once per PostgreSQL cluster, before the first Django migration on a fresh cluster.
- `apps/accounting/migrations/0017_hms_app_table_privileges.py`: grants only the privileges required by the current Accounting API flows.
- `apps/accounting/test_database_privileges.py`: checks role attributes and the privilege matrix.

## Apply on the Home PC

From the project root in PowerShell, after copying these files into the matching paths:

```powershell
Get-Content .\scripts\bootstrap_hms_app_role.sql -Raw | docker exec -i postgres-db psql -U admin -d postgres
python manage.py migrate accounting
python manage.py test apps.accounting -v 1
```

The role bootstrap is safe to rerun. It sets `hms_app` to `NOLOGIN`, `INHERIT`, and removes elevated role attributes. The migration assumes the role exists because `hms_app` is a PostgreSQL cluster role, not a database-local object.

## Privilege policy

- `accounts`: SELECT, INSERT, UPDATE
- `income_categories`, `expense_categories`: SELECT, INSERT
- `invoices`: SELECT, INSERT, UPDATE
- `invoice_items`: SELECT, INSERT
- `payments`, `expenses`: SELECT, INSERT, UPDATE
- `transactions`: SELECT, INSERT only; never UPDATE or DELETE
- `accounting_memberships`: SELECT only
- `public` schema: USAGE

No DELETE privilege is granted to `hms_app` on Accounting tables. Existing tests that issue narrower, duplicate `GRANT` statements can remain for now; they are redundant after this migration and can be cleaned up in a separate test-only change.

## Important deployment note

The migration must be run by a database owner/administrator that can grant privileges. The bootstrap SQL must be run by a PostgreSQL administrator with `CREATEROLE` (the current local `admin` superuser satisfies this). In production, provision the role through DBA/deployment infrastructure rather than relying on a Django application login with superuser rights.
