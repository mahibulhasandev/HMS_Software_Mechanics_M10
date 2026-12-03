from importlib import import_module

from django.db import migrations


def reconcile_guards(apps, schema_editor):
    # Both histories are now fully applied. Keep the Accounting branch's
    # tenant-scoped policies, composite keys, and append-only trigger function.
    legacy_keys = {
        "invoice_items": ["fk_invoice_items_hospital_invoice"],
        "payments": [
            "fk_payments_hospital_invoice", "fk_payments_hospital_account",
            "fk_payments_hospital_refunded_payment",
        ],
        "expenses": ["fk_expenses_hospital_category", "fk_expenses_hospital_account"],
        "transactions": [
            "fk_transactions_hospital_account", "fk_transactions_hospital_income_cat",
            "fk_transactions_hospital_expense_cat", "fk_transactions_hospital_payment",
            "fk_transactions_hospital_expense", "fk_transactions_hospital_reversed_tx",
        ],
    }
    for table, keys in legacy_keys.items():
        for key in keys:
            schema_editor.execute(f'ALTER TABLE "{table}" DROP CONSTRAINT "{key}"')

    policies = import_module("apps.accounting.migrations.0005_accounting_rls")
    for table in policies.ACCOUNTING_TABLES:
        schema_editor.execute(f'DROP POLICY "{table}_hospital_isolation" ON "{table}"')

    schema_editor.execute("""
        CREATE OR REPLACE TRIGGER trg_transactions_no_update_delete
        BEFORE UPDATE OR DELETE ON transactions FOR EACH ROW
        EXECUTE FUNCTION accounting_block_ledger_change()
    """)
    schema_editor.execute("""
        CREATE OR REPLACE TRIGGER trg_transactions_no_truncate
        BEFORE TRUNCATE ON transactions FOR EACH STATEMENT
        EXECUTE FUNCTION accounting_block_ledger_change()
    """)
    schema_editor.execute("DROP FUNCTION prevent_transactions_mutation()")
    schema_editor.execute(
        "REVOKE UPDATE ON income_categories, expense_categories, invoice_items FROM hms_app"
    )


class Migration(migrations.Migration):
    dependencies = [
        ("accounting", "0020_patient_billing_reference_validation"),
        ("accounting", "0004_payment_idempotency_key_and_more"),
    ]
    operations = [migrations.RunPython(reconcile_guards)]
