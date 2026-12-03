from django.db import migrations


FORWARD_SQL = """
-- 1. Ensure application RLS role exists for fresh databases
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hms_app') THEN
        CREATE ROLE hms_app NOLOGIN;
    END IF;
END
$$;

-- 2. Composite Foreign Keys enforcing same-hospital internal integrity
ALTER TABLE invoice_items
    ADD CONSTRAINT fk_invoice_items_hospital_invoice
    FOREIGN KEY (hospital_id, invoice_id)
    REFERENCES invoices (hospital_id, id)
    ON DELETE RESTRICT;

ALTER TABLE payments
    ADD CONSTRAINT fk_payments_hospital_invoice
    FOREIGN KEY (hospital_id, invoice_id)
    REFERENCES invoices (hospital_id, id)
    ON DELETE RESTRICT,
    ADD CONSTRAINT fk_payments_hospital_account
    FOREIGN KEY (hospital_id, account_id)
    REFERENCES accounts (hospital_id, id)
    ON DELETE RESTRICT,
    ADD CONSTRAINT fk_payments_hospital_refunded_payment
    FOREIGN KEY (hospital_id, refunded_payment_id)
    REFERENCES payments (hospital_id, id)
    ON DELETE RESTRICT;

ALTER TABLE expenses
    ADD CONSTRAINT fk_expenses_hospital_category
    FOREIGN KEY (hospital_id, expense_category_id)
    REFERENCES expense_categories (hospital_id, id)
    ON DELETE RESTRICT,
    ADD CONSTRAINT fk_expenses_hospital_account
    FOREIGN KEY (hospital_id, account_id)
    REFERENCES accounts (hospital_id, id)
    ON DELETE RESTRICT;

ALTER TABLE transactions
    ADD CONSTRAINT fk_transactions_hospital_account
    FOREIGN KEY (hospital_id, account_id)
    REFERENCES accounts (hospital_id, id)
    ON DELETE RESTRICT,
    ADD CONSTRAINT fk_transactions_hospital_income_cat
    FOREIGN KEY (hospital_id, income_category_id)
    REFERENCES income_categories (hospital_id, id)
    ON DELETE RESTRICT,
    ADD CONSTRAINT fk_transactions_hospital_expense_cat
    FOREIGN KEY (hospital_id, expense_category_id)
    REFERENCES expense_categories (hospital_id, id)
    ON DELETE RESTRICT,
    ADD CONSTRAINT fk_transactions_hospital_payment
    FOREIGN KEY (hospital_id, payment_id)
    REFERENCES payments (hospital_id, id)
    ON DELETE RESTRICT,
    ADD CONSTRAINT fk_transactions_hospital_expense
    FOREIGN KEY (hospital_id, expense_id)
    REFERENCES expenses (hospital_id, id)
    ON DELETE RESTRICT,
    ADD CONSTRAINT fk_transactions_hospital_reversed_tx
    FOREIGN KEY (hospital_id, reversed_transaction_id)
    REFERENCES transactions (hospital_id, id)
    ON DELETE RESTRICT;

-- 3. Append-only ledger enforcement on transactions (unconditionally blocks UPDATE, DELETE, TRUNCATE)
CREATE OR REPLACE FUNCTION prevent_transactions_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Transactions are append-only and cannot be modified, deleted, or truncated.';
END;
$$;

CREATE OR REPLACE TRIGGER trg_transactions_no_update_delete
    BEFORE UPDATE OR DELETE ON transactions
    FOR EACH ROW
    EXECUTE FUNCTION prevent_transactions_mutation();

CREATE OR REPLACE TRIGGER trg_transactions_no_truncate
    BEFORE TRUNCATE ON transactions
    FOR EACH STATEMENT
    EXECUTE FUNCTION prevent_transactions_mutation();

-- 4. Least-privilege grants for hms_app
GRANT USAGE ON SCHEMA public TO hms_app;
GRANT SELECT, INSERT, UPDATE ON
    accounts,
    income_categories,
    expense_categories,
    invoices,
    invoice_items,
    payments,
    expenses
TO hms_app;
GRANT SELECT, INSERT ON transactions TO hms_app;

-- 5. Row-Level Security (RLS) anchored to app.hospital_id across all 8 Accounting tables
DO $$
DECLARE
    tbl text;
    tables text[] := ARRAY[
        'accounts',
        'income_categories',
        'expense_categories',
        'invoices',
        'invoice_items',
        'payments',
        'expenses',
        'transactions'
    ];
BEGIN
    FOREACH tbl IN ARRAY tables LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY;', tbl);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY;', tbl);
        EXECUTE format(
            'CREATE POLICY %I ON %I USING (hospital_id = NULLIF(current_setting(''app.hospital_id'', true), '''')::uuid) WITH CHECK (hospital_id = NULLIF(current_setting(''app.hospital_id'', true), '''')::uuid);',
            tbl || '_hospital_isolation',
            tbl
        );
    END LOOP;
END
$$;
"""

REVERSE_SQL = """
DO $$
DECLARE
    tbl text;
    tables text[] := ARRAY[
        'accounts',
        'income_categories',
        'expense_categories',
        'invoices',
        'invoice_items',
        'payments',
        'expenses',
        'transactions'
    ];
BEGIN
    FOREACH tbl IN ARRAY tables LOOP
        EXECUTE format('DROP POLICY IF EXISTS %I ON %I;', tbl || '_hospital_isolation', tbl);
        EXECUTE format('ALTER TABLE %I NO FORCE ROW LEVEL SECURITY;', tbl);
        EXECUTE format('ALTER TABLE %I DISABLE ROW LEVEL SECURITY;', tbl);
    END LOOP;
END
$$;

DROP TRIGGER IF EXISTS trg_transactions_no_truncate ON transactions;
DROP TRIGGER IF EXISTS trg_transactions_no_update_delete ON transactions;
DROP FUNCTION IF EXISTS prevent_transactions_mutation();

ALTER TABLE transactions
    DROP CONSTRAINT IF EXISTS fk_transactions_hospital_reversed_tx,
    DROP CONSTRAINT IF EXISTS fk_transactions_hospital_expense,
    DROP CONSTRAINT IF EXISTS fk_transactions_hospital_payment,
    DROP CONSTRAINT IF EXISTS fk_transactions_hospital_expense_cat,
    DROP CONSTRAINT IF EXISTS fk_transactions_hospital_income_cat,
    DROP CONSTRAINT IF EXISTS fk_transactions_hospital_account;

ALTER TABLE expenses
    DROP CONSTRAINT IF EXISTS fk_expenses_hospital_account,
    DROP CONSTRAINT IF EXISTS fk_expenses_hospital_category;

ALTER TABLE payments
    DROP CONSTRAINT IF EXISTS fk_payments_hospital_refunded_payment,
    DROP CONSTRAINT IF EXISTS fk_payments_hospital_account,
    DROP CONSTRAINT IF EXISTS fk_payments_hospital_invoice;

ALTER TABLE invoice_items
    DROP CONSTRAINT IF EXISTS fk_invoice_items_hospital_invoice;
"""


class Migration(migrations.Migration):

    dependencies = [
        ("accounting", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(sql=FORWARD_SQL, reverse_sql=REVERSE_SQL),
    ]
