from django.db import migrations


FORWARD_SQL = """
-- Category endpoints and invoice-item endpoints currently expose
-- creation/read operations only. Remove stale direct UPDATE grants
-- from the restricted application role.
REVOKE UPDATE
ON TABLE
    public.income_categories,
    public.expense_categories,
    public.invoice_items
FROM hms_app;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("accounting", "0017_hms_app_table_privileges"),
    ]

    operations = [
        # Intentionally irreversible: prior UPDATE grants were privilege
        # drift, not part of the intended 0017 permission matrix. Re-granting
        # them on rollback would create an insecure state on fresh databases.
        migrations.RunSQL(
            sql=FORWARD_SQL,
        ),
    ]
