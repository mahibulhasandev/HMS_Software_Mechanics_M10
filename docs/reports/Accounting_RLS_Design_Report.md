# Accounting Department — PostgreSQL RLS Security Design Report

**Project:** HMS_Software_Mechanics_M10  
**Date:** 2026-11-28  
**Engineer:** Senior PostgreSQL Security Engineer / Django Backend Architect  
**Task:** Design Review — PostgreSQL Row Level Security for Accounting  
**Classification:** Design-only. No code, schema, or database changes have been made.

---

## 1. Current Database Security State

All findings are based on live database inspection and source code review. No assumptions.

### 1.1 Database Connection Identity

| Property | Value |
|---|---|
| PostgreSQL version | 16.16 (Alpine) |
| Django `DATABASES['default']['USER']` | `admin` |
| Active DB user at runtime | `admin` |
| `admin` is superuser | **Yes** (`rolsuper = true`) |
| `admin` has BYPASSRLS | **Yes** (`rolbypassrls = true`) |
| `hms_app` exists | **Yes** |
| `hms_app` is superuser | No |
| `hms_app` has BYPASSRLS | **No** (`rolbypassrls = false`) |
| `hms_app` inherits roles | Yes (`rolinherit = true`) |

> [!CAUTION]
> **Critical gap:** Django connects as `admin`, which is a PostgreSQL superuser with `BYPASSRLS`. This means **RLS has zero effect** on any query executed through the standard Django ORM. Even after enabling RLS and creating policies, the `admin` user bypasses them entirely. This is the most important design constraint in this system.

### 1.2 Table Ownership

All eight accounting tables (`accounts`, `transactions`, `invoices`, `invoice_items`, `payments`, `expenses`, `expense_categories`, `income_categories`) are owned by `admin`.

**Grants to `hms_app`:** None currently exist. The test's `setUpTestData` grants `SELECT, INSERT, UPDATE ON accounts TO hms_app` manually — but this grant is scoped to the Django test database and is recreated per test run.

### 1.3 Row Level Security Status

**All tables: RLS disabled. No policies. No triggers.**

This is confirmed by direct pg_class and pg_policies inspection:
```
accounts:        relrowsecurity=False, relforcerowsecurity=False
transactions:    relrowsecurity=False, relforcerowsecurity=False
(all 8 tables identical)
```

### 1.4 Application-Level Tenant Enforcement

The existing application uses **Django ORM-level filtering** (`qs.filter(hospital_id=...)`) enforced through:
- Permission classes in `apps/core/permissions.py` (`IsHospitalEmployee`, `IsHospitalAdmin`, `IsSameHospitalObject`)
- Queryset scoping in ViewSets (`get_queryset` with `hospital_id` filter)
- No database-level tenant isolation exists anywhere

No middleware injects `SET LOCAL app.hospital_id` — tenant context is Django-layer-only.

### 1.5 Connection Pooling

| Setting | Value |
|---|---|
| `CONN_MAX_AGE` | Not set (defaults to 0 — new connection per request) |
| `ATOMIC_REQUESTS` | Not set (not enabled) |
| External connection pooler | None (PgBouncer/pgpool not in docker-compose) |
| `OPTIONS` in DATABASES | None |

> [!NOTE]
> The absence of `CONN_MAX_AGE` / persistent connections is actually **favorable** for RLS: each request gets a fresh connection, so there is no risk of tenant context leaking between requests via connection reuse. If persistent connections or PgBouncer are added later, this design must be re-evaluated.

---

## 2. Financial Table Inventory

### 2.1 HospitalOwnedModel Base

All accounting tables inherit from:
```python
class HospitalOwnedModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital_id = models.UUIDField()
    class Meta:
        abstract = True
```

Every table has a `hospital_id UUID` column — this is the partition key for RLS.

### 2.2 Table Inventory and Mutability Classification

| Table | `db_table` | Business Mutability | RLS Required | Append-Only |
|---|---|---|---|---|
| Account | `accounts` | Mutable (admin manages) | ✅ Yes | No |
| IncomeCategory | `income_categories` | Mutable | ✅ Yes | No |
| ExpenseCategory | `expense_categories` | Mutable | ✅ Yes | No |
| Invoice | `invoices` | Mutable (status changes) | ✅ Yes | No |
| InvoiceItem | `invoice_items` | Mutable (voiding) | ✅ Yes | No |
| Payment | `payments` | Restricted (voiding only) | ✅ Yes | No |
| Expense | `expenses` | Mutable (approval workflow) | ✅ Yes | No |
| **Transaction** | **`transactions`** | **Immutable ledger** | ✅ Yes | **Yes** |

### 2.3 Relationship Diagram

```
Account ──┐
          ├── Expense ──────── Transaction (append-only)
          │     └── ExpenseCategory
          │
          ├── Payment ───────── Transaction (append-only)
          │     └── Invoice
          │           └── InvoiceItem
          │
          └── Transaction (via reversed_transaction)

IncomeCategory ─── Transaction
ExpenseCategory ── Transaction
```

All foreign keys use `db_constraint=False` — referential integrity is intentionally managed at the application layer. This is correct for a multi-tenant schema where cross-hospital FK violations would be caught by RLS policies rather than DB constraints.

---

## 3. Proposed RLS Policy Design

### 3.1 Core Design Principles

1. **Django connects as `admin` (BYPASSRLS).** RLS cannot protect data from the main Django ORM. The RLS layer protects data from the **`hms_app` restricted role only** — used in explicit security tests and future audit/reporting jobs.
2. **Tenant context is passed via `SET LOCAL`** (transaction-scoped) using `set_config('app.hospital_id', ..., true)`. The `true` flag makes it transaction-local, resetting at transaction end.
3. **`FORCE ROW LEVEL SECURITY`** must be applied to ensure the **table owner** (`admin`) is also subject to policies when explicitly switching to `hms_app` role in a transaction.
4. **Policy granularity:** Separate policies per command (`SELECT`, `INSERT`, `UPDATE`, `DELETE`) allow precise control.
5. **Empty string context = no access.** When `app.hospital_id` is empty or not set, `current_setting('app.hospital_id', true)` returns `''` or `NULL`. Policies must handle this — an empty context produces an empty UUID cast, which must deny all rows.

### 3.2 Session Variable Naming

The tests use `app.hospital_id` (not `app.current_hospital_id`):
```python
cursor.execute("SELECT set_config('app.hospital_id', %s, true)", [str(hospital_id) if hospital_id else ""])
```

**Use `app.hospital_id` throughout.** Do not use `app.current_hospital_id` — this would break the existing tests.

> [!IMPORTANT]
> PostgreSQL requires custom GUC parameters like `app.hospital_id` to be declared in `postgresql.conf` using `custom_variable_classes` (PostgreSQL ≤ 9.1) or simply used with `current_setting(..., true)` (PostgreSQL 9.2+ with the `missing_ok = true` flag). PostgreSQL 16 supports this natively — no `postgresql.conf` change needed.

### 3.3 `accounts` Table — Full RLS Policy Set

```sql
-- Enable RLS
ALTER TABLE accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE accounts FORCE ROW LEVEL SECURITY;

-- Helper: safely parse hospital_id from session variable
-- Returns NULL when not set or empty, causing all USING clauses to deny
-- (NULL = anything is UNKNOWN, which is treated as FALSE in RLS USING)

-- SELECT: see only own hospital's rows
CREATE POLICY acct_select ON accounts
    FOR SELECT
    TO hms_app
    USING (
        hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid
    );

-- INSERT: can only insert rows belonging to the declared hospital
CREATE POLICY acct_insert ON accounts
    FOR INSERT
    TO hms_app
    WITH CHECK (
        hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid
    );

-- UPDATE: can only update own hospital's rows; cannot change hospital_id
CREATE POLICY acct_update ON accounts
    FOR UPDATE
    TO hms_app
    USING (
        hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid
    )
    WITH CHECK (
        hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid
    );

-- DELETE: explicitly deny all deletes by hms_app (admin role may delete via Django ORM)
-- No DELETE policy = DELETE denied for hms_app when RLS is active
```

> [!NOTE]
> **`WITH CHECK` on UPDATE** prevents re-parenting rows to another hospital — a critical security property. If a row's `hospital_id` is updated to a different hospital, the `WITH CHECK` clause fails, raising `ERROR: new row violates row-level security policy`.

### 3.4 Policy Template for All Other Hospital-Owned Tables

Apply the same pattern to: `income_categories`, `expense_categories`, `invoices`, `invoice_items`, `payments`, `expenses`.

```sql
-- Pattern (replace <table> and <policy_prefix>):
ALTER TABLE <table> ENABLE ROW LEVEL SECURITY;
ALTER TABLE <table> FORCE ROW LEVEL SECURITY;

CREATE POLICY <prefix>_select ON <table>
    FOR SELECT TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY <prefix>_insert ON <table>
    FOR INSERT TO hms_app
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY <prefix>_update ON <table>
    FOR UPDATE TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid)
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

-- No DELETE policy → DELETE denied for hms_app
```

### 3.5 `transactions` Table — Append-Only + RLS

The `transactions` table needs both RLS and an append-only trigger. The trigger fires before RLS is evaluated (triggers run first), so the trigger must only fire for the DML command, not check context.

```sql
ALTER TABLE transactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE transactions FORCE ROW LEVEL SECURITY;

CREATE POLICY txn_select ON transactions
    FOR SELECT TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY txn_insert ON transactions
    FOR INSERT TO hms_app
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

-- No UPDATE or DELETE policy → denied for hms_app
-- But even admin role (which bypasses RLS) is blocked by the trigger below
```

### 3.6 `NULLIF` vs `try_cast` Consideration

`NULLIF(current_setting('app.hospital_id', true), '')::uuid`

- If the session variable is unset: `current_setting(..., true)` returns `NULL`; `NULLIF(NULL, '')` = `NULL`; `NULL::uuid` = `NULL`; `hospital_id = NULL` = `UNKNOWN` → **row denied** ✅
- If the session variable is `''` (empty string): `NULLIF('', '')` = `NULL` → **row denied** ✅
- If the session variable is a valid UUID string: cast to `uuid` → **comparison proceeds** ✅
- If the session variable is a malformed string: cast to `uuid` raises `invalid input syntax` → **ERROR, not silent bypass** ✅ (acceptable; well-formed context is caller's responsibility)

---

## 4. Append-Only Trigger Design

### 4.1 Business Rule

The `transactions` table is a **financial ledger**. Each entry records a monetary event (income, expense, refund, reversal). Financial regulations and audit requirements mandate that ledger entries cannot be modified or deleted after creation. Corrections are made by creating new `reversal` entries, not by editing existing rows.

**Blocked operations:**
- `UPDATE` on any row in `transactions` (by any role, including `admin`)
- `DELETE` on any row in `transactions`
- `TRUNCATE` on the `transactions` table

**Allowed operations:**
- `INSERT` (creating a new ledger entry)
- `SELECT` (reading; subject to RLS for `hms_app`)

### 4.2 Why a Trigger, Not an RLS Policy

RLS cannot block the `admin` superuser (BYPASSRLS). The append-only constraint must apply to **all roles including superusers**. Database triggers fire before RLS evaluation and are not bypassed by BYPASSRLS — only `session_replication_role = replica` can suppress triggers.

### 4.3 Trigger Function and Trigger Definitions

```sql
-- Shared function used by both ROW and STATEMENT triggers
CREATE OR REPLACE FUNCTION enforce_transactions_append_only()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
BEGIN
    RAISE EXCEPTION 'Transactions are append-only'
        USING ERRCODE = 'restrict_violation';
END;
$$;

-- Block UPDATE (row-level, fires per-row for clear error context)
CREATE TRIGGER trg_transactions_no_update
    BEFORE UPDATE ON transactions
    FOR EACH ROW
    EXECUTE FUNCTION enforce_transactions_append_only();

-- Block DELETE (row-level)
CREATE TRIGGER trg_transactions_no_delete
    BEFORE DELETE ON transactions
    FOR EACH ROW
    EXECUTE FUNCTION enforce_transactions_append_only();

-- Block TRUNCATE (statement-level; TRUNCATE has no row-level trigger support)
CREATE TRIGGER trg_transactions_no_truncate
    BEFORE TRUNCATE ON transactions
    FOR EACH STATEMENT
    EXECUTE FUNCTION enforce_transactions_append_only();
```

> [!IMPORTANT]
> The exception message **must be exactly** `'Transactions are append-only'` — the existing `LedgerSecurityTests` use `assertRaisesMessage(DatabaseError, "Transactions are append-only")` which performs a substring match. Any deviation will cause test failures.

> [!NOTE]
> `SECURITY DEFINER` on the trigger function ensures it runs with the function owner's privileges, not the calling role's. This prevents a low-privilege role from crafting a session that skips the trigger. Combined with PostgreSQL 16's trigger semantics, this is correct.

### 4.4 Why `ERRCODE = 'restrict_violation'`

Using `ERRCODE = 'restrict_violation'` (SQLSTATE `23001`) maps to Django's `IntegrityError` subclass. However, `LedgerSecurityTests` catches `DatabaseError` (the parent), so either ERRCODE works. Using `restrict_violation` is semantically more accurate than a generic error.

---

## 5. Required Database Role Privileges

### 5.1 `hms_app` Role Configuration

The `hms_app` role already exists with `rolbypassrls = false`. It needs the following grants:

```sql
-- Schema access
GRANT USAGE ON SCHEMA public TO hms_app;

-- Table-level grants (per-table, explicit — not GRANT ALL)
GRANT SELECT, INSERT, UPDATE ON accounts TO hms_app;
GRANT SELECT, INSERT, UPDATE ON income_categories TO hms_app;
GRANT SELECT, INSERT, UPDATE ON expense_categories TO hms_app;
GRANT SELECT, INSERT, UPDATE ON invoices TO hms_app;
GRANT SELECT, INSERT, UPDATE ON invoice_items TO hms_app;
GRANT SELECT, INSERT, UPDATE ON payments TO hms_app;
GRANT SELECT, INSERT, UPDATE ON expenses TO hms_app;
GRANT SELECT, INSERT ON transactions TO hms_app;    -- No UPDATE/DELETE

-- Sequence access (required for auto-generated PKs if any sequences exist)
-- UUIDs are generated in Python (uuid4), so sequences are not needed here.
```

> [!NOTE]
> `DELETE` is intentionally **not granted** to `hms_app` for any accounting table. Even if no RLS policy blocks a delete, the missing grant is an additional defense-in-depth layer.

### 5.2 `admin` Role — BYPASSRLS Warning

The `admin` role **bypasses RLS completely**. This is a fundamental constraint of PostgreSQL: superusers and roles with `BYPASSRLS` are not subject to row security policies. The append-only trigger on `transactions` is the only protection that also applies to `admin`.

**All Django ORM queries (run as `admin`) will see all rows from all hospitals.** The existing application-layer permission checks (`qs.filter(hospital_id=...)`) remain the primary enforcement mechanism for the HTTP API layer. RLS/triggers provide database-layer defense-in-depth for the `hms_app` role only.

If true database-level multi-tenancy is required for the main application, the connection user must be changed from `admin` to `hms_app`, and a middleware must inject the hospital context into every request's DB session.

### 5.3 Migration Execution Privileges

The migration DDL requires:
- `ALTER TABLE ... ENABLE ROW LEVEL SECURITY` → requires table owner (`admin` owns all tables ✅)
- `CREATE POLICY` → requires table owner ✅
- `GRANT ... TO hms_app` → requires the grantor to have the privilege with `GRANT OPTION`, or be superuser. `admin` is superuser ✅
- `CREATE FUNCTION` → `admin` can create functions ✅
- `CREATE TRIGGER` → requires table owner ✅

**All required DDL can be executed by the existing `admin` user.**

---

## 6. Migration Implementation Plan

### 6.1 Migration File: `0002_rls_and_triggers.py`

**Location:** `apps/accounting/migrations/0002_rls_and_triggers.py`  
**Depends on:** `('accounting', '0001_initial')`  
**Type:** `migrations.RunSQL` only — no Django model changes

#### 6.1.1 Forward SQL (Apply)

```python
# apps/accounting/migrations/0002_rls_and_triggers.py
from django.db import migrations

# ---------------------------------------------------------------------------
# Forward SQL — applied in one transaction
# ---------------------------------------------------------------------------
FORWARD_SQL = """
-- ============================================================
-- STEP 1: Grant schema and table access to hms_app
-- ============================================================
GRANT USAGE ON SCHEMA public TO hms_app;

GRANT SELECT, INSERT, UPDATE ON accounts TO hms_app;
GRANT SELECT, INSERT, UPDATE ON income_categories TO hms_app;
GRANT SELECT, INSERT, UPDATE ON expense_categories TO hms_app;
GRANT SELECT, INSERT, UPDATE ON invoices TO hms_app;
GRANT SELECT, INSERT, UPDATE ON invoice_items TO hms_app;
GRANT SELECT, INSERT, UPDATE ON payments TO hms_app;
GRANT SELECT, INSERT, UPDATE ON expenses TO hms_app;
GRANT SELECT, INSERT ON transactions TO hms_app;

-- ============================================================
-- STEP 2: Enable RLS on all hospital-owned accounting tables
-- ============================================================
ALTER TABLE accounts           ENABLE ROW LEVEL SECURITY;
ALTER TABLE accounts           FORCE ROW LEVEL SECURITY;

ALTER TABLE income_categories  ENABLE ROW LEVEL SECURITY;
ALTER TABLE income_categories  FORCE ROW LEVEL SECURITY;

ALTER TABLE expense_categories ENABLE ROW LEVEL SECURITY;
ALTER TABLE expense_categories FORCE ROW LEVEL SECURITY;

ALTER TABLE invoices            ENABLE ROW LEVEL SECURITY;
ALTER TABLE invoices            FORCE ROW LEVEL SECURITY;

ALTER TABLE invoice_items       ENABLE ROW LEVEL SECURITY;
ALTER TABLE invoice_items       FORCE ROW LEVEL SECURITY;

ALTER TABLE payments            ENABLE ROW LEVEL SECURITY;
ALTER TABLE payments            FORCE ROW LEVEL SECURITY;

ALTER TABLE expenses            ENABLE ROW LEVEL SECURITY;
ALTER TABLE expenses            FORCE ROW LEVEL SECURITY;

ALTER TABLE transactions        ENABLE ROW LEVEL SECURITY;
ALTER TABLE transactions        FORCE ROW LEVEL SECURITY;

-- ============================================================
-- STEP 3: RLS policies — accounts
-- ============================================================
CREATE POLICY acct_select ON accounts
    FOR SELECT TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY acct_insert ON accounts
    FOR INSERT TO hms_app
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY acct_update ON accounts
    FOR UPDATE TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid)
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

-- ============================================================
-- STEP 4: RLS policies — income_categories
-- ============================================================
CREATE POLICY inc_cat_select ON income_categories
    FOR SELECT TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY inc_cat_insert ON income_categories
    FOR INSERT TO hms_app
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY inc_cat_update ON income_categories
    FOR UPDATE TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid)
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

-- ============================================================
-- STEP 5: RLS policies — expense_categories
-- ============================================================
CREATE POLICY exp_cat_select ON expense_categories
    FOR SELECT TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY exp_cat_insert ON expense_categories
    FOR INSERT TO hms_app
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY exp_cat_update ON expense_categories
    FOR UPDATE TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid)
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

-- ============================================================
-- STEP 6: RLS policies — invoices
-- ============================================================
CREATE POLICY inv_select ON invoices
    FOR SELECT TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY inv_insert ON invoices
    FOR INSERT TO hms_app
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY inv_update ON invoices
    FOR UPDATE TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid)
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

-- ============================================================
-- STEP 7: RLS policies — invoice_items
-- ============================================================
CREATE POLICY inv_item_select ON invoice_items
    FOR SELECT TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY inv_item_insert ON invoice_items
    FOR INSERT TO hms_app
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY inv_item_update ON invoice_items
    FOR UPDATE TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid)
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

-- ============================================================
-- STEP 8: RLS policies — payments
-- ============================================================
CREATE POLICY pay_select ON payments
    FOR SELECT TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY pay_insert ON payments
    FOR INSERT TO hms_app
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY pay_update ON payments
    FOR UPDATE TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid)
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

-- ============================================================
-- STEP 9: RLS policies — expenses
-- ============================================================
CREATE POLICY exp_select ON expenses
    FOR SELECT TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY exp_insert ON expenses
    FOR INSERT TO hms_app
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY exp_update ON expenses
    FOR UPDATE TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid)
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

-- ============================================================
-- STEP 10: RLS policies — transactions (SELECT + INSERT only)
-- ============================================================
CREATE POLICY txn_select ON transactions
    FOR SELECT TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY txn_insert ON transactions
    FOR INSERT TO hms_app
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

-- ============================================================
-- STEP 11: Append-only trigger on transactions
-- ============================================================
CREATE OR REPLACE FUNCTION enforce_transactions_append_only()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
BEGIN
    RAISE EXCEPTION 'Transactions are append-only'
        USING ERRCODE = 'restrict_violation';
END;
$$;

CREATE TRIGGER trg_transactions_no_update
    BEFORE UPDATE ON transactions
    FOR EACH ROW
    EXECUTE FUNCTION enforce_transactions_append_only();

CREATE TRIGGER trg_transactions_no_delete
    BEFORE DELETE ON transactions
    FOR EACH ROW
    EXECUTE FUNCTION enforce_transactions_append_only();

CREATE TRIGGER trg_transactions_no_truncate
    BEFORE TRUNCATE ON transactions
    FOR EACH STATEMENT
    EXECUTE FUNCTION enforce_transactions_append_only();
"""
```

#### 6.1.2 Reverse SQL (Rollback)

```python
REVERSE_SQL = """
-- ============================================================
-- Rollback: remove triggers
-- ============================================================
DROP TRIGGER IF EXISTS trg_transactions_no_truncate ON transactions;
DROP TRIGGER IF EXISTS trg_transactions_no_delete   ON transactions;
DROP TRIGGER IF EXISTS trg_transactions_no_update   ON transactions;
DROP FUNCTION IF EXISTS enforce_transactions_append_only();

-- ============================================================
-- Rollback: drop all RLS policies
-- ============================================================
DROP POLICY IF EXISTS acct_select    ON accounts;
DROP POLICY IF EXISTS acct_insert    ON accounts;
DROP POLICY IF EXISTS acct_update    ON accounts;

DROP POLICY IF EXISTS inc_cat_select ON income_categories;
DROP POLICY IF EXISTS inc_cat_insert ON income_categories;
DROP POLICY IF EXISTS inc_cat_update ON income_categories;

DROP POLICY IF EXISTS exp_cat_select ON expense_categories;
DROP POLICY IF EXISTS exp_cat_insert ON expense_categories;
DROP POLICY IF EXISTS exp_cat_update ON expense_categories;

DROP POLICY IF EXISTS inv_select     ON invoices;
DROP POLICY IF EXISTS inv_insert     ON invoices;
DROP POLICY IF EXISTS inv_update     ON invoices;

DROP POLICY IF EXISTS inv_item_select ON invoice_items;
DROP POLICY IF EXISTS inv_item_insert ON invoice_items;
DROP POLICY IF EXISTS inv_item_update ON invoice_items;

DROP POLICY IF EXISTS pay_select     ON payments;
DROP POLICY IF EXISTS pay_insert     ON payments;
DROP POLICY IF EXISTS pay_update     ON payments;

DROP POLICY IF EXISTS exp_select     ON expenses;
DROP POLICY IF EXISTS exp_insert     ON expenses;
DROP POLICY IF EXISTS exp_update     ON expenses;

DROP POLICY IF EXISTS txn_select     ON transactions;
DROP POLICY IF EXISTS txn_insert     ON transactions;

-- ============================================================
-- Rollback: disable RLS
-- ============================================================
ALTER TABLE accounts           DISABLE ROW LEVEL SECURITY;
ALTER TABLE income_categories  DISABLE ROW LEVEL SECURITY;
ALTER TABLE expense_categories DISABLE ROW LEVEL SECURITY;
ALTER TABLE invoices            DISABLE ROW LEVEL SECURITY;
ALTER TABLE invoice_items       DISABLE ROW LEVEL SECURITY;
ALTER TABLE payments            DISABLE ROW LEVEL SECURITY;
ALTER TABLE expenses            DISABLE ROW LEVEL SECURITY;
ALTER TABLE transactions        DISABLE ROW LEVEL SECURITY;

-- ============================================================
-- Rollback: revoke grants
-- ============================================================
REVOKE SELECT, INSERT, UPDATE ON accounts          FROM hms_app;
REVOKE SELECT, INSERT, UPDATE ON income_categories FROM hms_app;
REVOKE SELECT, INSERT, UPDATE ON expense_categories FROM hms_app;
REVOKE SELECT, INSERT, UPDATE ON invoices          FROM hms_app;
REVOKE SELECT, INSERT, UPDATE ON invoice_items     FROM hms_app;
REVOKE SELECT, INSERT, UPDATE ON payments          FROM hms_app;
REVOKE SELECT, INSERT, UPDATE ON expenses          FROM hms_app;
REVOKE SELECT, INSERT          ON transactions      FROM hms_app;
REVOKE USAGE ON SCHEMA public  FROM hms_app;
"""
```

#### 6.1.3 Complete Migration Class

```python
class Migration(migrations.Migration):

    dependencies = [
        ("accounting", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(
            sql=FORWARD_SQL,
            reverse_sql=REVERSE_SQL,
        ),
    ]
```

> [!IMPORTANT]
> `RunSQL` runs inside Django's migration transaction by default. PostgreSQL allows DDL inside transactions (`ALTER TABLE`, `CREATE POLICY`, `CREATE TRIGGER`, `CREATE FUNCTION`, `GRANT`), so this is safe. If a step fails mid-migration, the entire migration transaction rolls back cleanly.

---

## 7. Rollback Strategy

### 7.1 Django Migration Rollback

```bash
python manage.py migrate accounting 0001_initial
```

This runs `REVERSE_SQL`, which drops all policies, disables RLS, drops triggers, drops the function, and revokes grants. The tables revert to their pre-RLS state with all data intact.

### 7.2 Manual Emergency Rollback

If `migrate --reverse` is unavailable (e.g., in production with migration tracking inconsistency):

```sql
-- Connect as admin superuser, then run REVERSE_SQL manually
-- No data is modified; only DDL objects are removed
```

### 7.3 Test Database Behavior

Django creates a fresh test database on each test run (`--keepdb` flag excepted). The migration runs automatically on test database creation. The `setUpTestData` grants in `test_rls.py` are **redundant** after the migration adds grants — but they are harmless (granting an already-granted privilege is a no-op).

---

## 8. Test Plan

### 8.1 Existing Tests — Root Cause Analysis and Fix Assessment

#### `RLSSecurityTests` (`test_rls.py`) — 5 tests, all failing

| Test | Why It Fails Now | Will Pass After Migration |
|---|---|---|
| `test_no_hospital_context` | RLS not enabled — all rows visible | ✅ Yes |
| `test_hospital_a_isolation` | RLS not enabled — both hospitals visible | ✅ Yes |
| `test_hospital_b_isolation` | RLS not enabled — both hospitals visible | ✅ Yes |
| `test_cross_hospital_insert_blocked` | No `WITH CHECK` policy — insert succeeds | ✅ Yes |
| `test_cross_hospital_update_blocked` | No `WITH CHECK` on UPDATE — succeeds | ✅ Yes |

**All 5 correctly represent the intended security contract.**

#### `LedgerSecurityTests` (`tests.py`) — 3 failing, 1 passing

| Test | Why It Fails Now | Will Pass After Migration |
|---|---|---|
| `test_insert_allowed` | Passes (INSERT works without restrictions) | ✅ Continues to pass |
| `test_update_blocked` | No trigger — UPDATE succeeds | ✅ Yes |
| `test_delete_blocked` | No trigger — DELETE succeeds | ✅ Yes |
| `test_truncate_blocked` | No trigger — TRUNCATE succeeds | ✅ Yes |

**All 3 correctly represent the intended immutability contract.**

### 8.2 Test Design Concerns and Gaps

#### Concern 1: `setUpTestData` grants duplicate the migration grants

The test's `setUpTestData` grants `SELECT, INSERT, UPDATE ON accounts TO hms_app`. After the migration, these grants already exist. This is a no-op in PostgreSQL — no test change needed, but it's redundant.

#### Concern 2: `as_hospital` context manager uses `transaction.atomic()`

The `as_hospital` context manager wraps everything in an atomic savepoint:
```python
@contextmanager
def as_hospital(self, hospital_id=None):
    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL ROLE hms_app")
                cursor.execute("SELECT set_config('app.hospital_id', %s, true)", [...])
            yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute("RESET ROLE")
```

**Issue: `SET LOCAL` is transaction-scoped, so it resets at the end of the `transaction.atomic()` block. The `RESET ROLE` in `finally` runs AFTER the atomic block commits, which may execute in a different transaction context.**

This is acceptable for tests because `TestCase` wraps each test in a transaction that is rolled back — the connection state is effectively reset between tests. For production use, the middleware approach must be more careful.

#### Concern 3: `FORCE ROW LEVEL SECURITY` affects `admin` indirectly

`FORCE ROW LEVEL SECURITY` means that even the table owner (`admin`) is subject to RLS policies when they exist **and** when `admin` has not set `SET LOCAL ROLE` to bypass. However, since `admin` has `rolbypassrls = true`, policies do NOT apply to `admin` even with `FORCE ROW LEVEL SECURITY`. The flag only matters for table owners who do NOT have `BYPASSRLS`.

**This design is correct.** The `admin` Django application user is unaffected by RLS. `hms_app` (which lacks BYPASSRLS) is fully subject to policies.

### 8.3 Missing Test Coverage (Recommended Additions)

The following edge cases are not tested but should be:

| Missing Test | Scenario | Expected Behavior |
|---|---|---|
| `test_role_reset_after_transaction` | After `as_hospital` exits, verify role returns to `admin` | `SELECT current_user` = `admin` |
| `test_empty_string_hospital_context` | `set_config('app.hospital_id', '', true)` as `hms_app` | `visible_accounts()` = `{}` |
| `test_other_tables_isolated` | `income_categories`, `expense_categories` with hospital context | Same isolation as `accounts` |
| `test_hms_app_cannot_delete` | `hms_app` tries `DELETE FROM accounts` | `DatabaseError` (no DELETE grant) |
| `test_hms_app_cannot_delete_transactions` | `hms_app` tries `DELETE FROM transactions` | `DatabaseError` |
| `test_admin_can_see_all_hospitals` | `admin` reads without hospital context | Returns all hospitals' rows |
| `test_transactions_insert_ok` | As `hms_app`, INSERT into `transactions` with correct context | Succeeds |
| `test_cross_hospital_transaction_insert_blocked` | `hms_app` inserts transaction for wrong hospital | `DatabaseError` (WITH CHECK fails) |
| `test_reversal_does_not_modify_original` | Reversal creates new row, not UPDATE | Passes (INSERT allowed) |

---

## 9. Risks and Deployment Considerations

### 9.1 Critical Risk — `admin` BYPASSRLS

**Risk:** The main Django application runs as `admin`, which bypasses RLS entirely. Any bug in Django-layer filtering (`qs.filter(hospital_id=...)`) directly exposes cross-hospital data. RLS only provides protection for direct `hms_app` connections.

**Mitigation:** This is the current architecture. The RLS layer adds defense-in-depth for restricted operations (audit tools, reporting jobs, background tasks run as `hms_app`). Full database-level protection requires migrating the application connection to `hms_app` with per-request middleware — this is a significant architectural change outside the current scope.

**Long-term recommendation:** Create a Django middleware that:
1. Calls `SET LOCAL app.hospital_id = %s` at the start of each request (inside `transaction.atomic()`).
2. Runs the view handler.
3. Commits the transaction (resetting `SET LOCAL`).
4. Configure `ATOMIC_REQUESTS = True` in `DATABASES` to make every request a transaction.

### 9.2 Connection Pooling Risk

Currently no pooler exists (`CONN_MAX_AGE = 0`). If PgBouncer is introduced in `transaction` pooling mode, `SET LOCAL` becomes unreliable because transactions are not pinned to a single connection. PgBouncer `session` pooling mode preserves `SET LOCAL` safety.

**Rule:** If a connection pooler is introduced, it must use **session mode**, not transaction mode, for the `hms_app` connection.

### 9.3 Test Database Creation Requires `hms_app` to Exist

The `CREATE DATABASE` for the test database is run by `admin`. The `hms_app` role must exist in the PostgreSQL cluster before tests run. Verified: `hms_app` exists in the production Postgres 16 instance. If a fresh PostgreSQL instance is provisioned (e.g., CI environment), `hms_app` must be created first.

**Recommendation:** Add a Docker init script or `conftest.py` that creates `hms_app` if it does not exist.

### 9.4 `FORCE ROW LEVEL SECURITY` and Django Admin

After applying `FORCE ROW LEVEL SECURITY`, the `admin` user (BYPASSRLS) is unaffected. Django Admin (`/admin/`) runs as `admin` and continues to see all rows. This is correct for a superadmin panel.

### 9.5 Migration Atomicity

`RunSQL` runs within a migration transaction. If any SQL statement in `FORWARD_SQL` fails, the entire migration rolls back cleanly. No partial state is possible.

### 9.6 `NULLIF` Cast Error on Malformed UUIDs

If a caller sets `app.hospital_id` to a malformed string (e.g., `"not-a-uuid"`), `NULLIF(...)::uuid` raises `invalid input syntax for type uuid`. This is intentional — callers must pass a valid UUID or empty string. The Django `uuid4()` values are always valid.

---

## 10. Summary Table

| Item | Status | Notes |
|---|---|---|
| `hms_app` role exists | ✅ Verified | No BYPASSRLS |
| `admin` has BYPASSRLS | ✅ Verified — **Critical** | RLS won't affect Django ORM |
| All tables owned by `admin` | ✅ Verified | Migration can run as `admin` |
| No existing RLS policies | ✅ Confirmed | Clean baseline |
| No existing triggers | ✅ Confirmed | Clean baseline |
| No connection pooling | ✅ Confirmed | Safe for `SET LOCAL` |
| Tenant context variable | `app.hospital_id` | Exact name from tests |
| Tables needing RLS | 8 (all HospitalOwnedModel) | All accounting tables |
| Tables needing append-only | `transactions` only | Ledger immutability |
| Migration complexity | Low | Single `RunSQL` operation |
| Rollback available | ✅ Yes | Via `migrate 0001_initial` |
| Test pass rate after migration | 9/9 expected | All 8 failures resolved |
| Missing tests identified | 9 | Edge cases and role reset |
| Deployment blocker | None for dev | Production needs `hms_app` creation in CI |
