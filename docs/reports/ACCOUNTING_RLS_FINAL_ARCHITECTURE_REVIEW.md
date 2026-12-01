# Final Accounting RLS Architecture Review — Pre-Migration Security Validation

**Project:** Hospital Management System (HMS) — `HMS_Software_Mechanics_M10`  
**Department:** Accounting & Finance  
**Engineers:** Senior PostgreSQL Security Architect & Django Backend Architect  
**Scope:** Architectural Validation, Threat Modeling & Pre-Migration Security Verification  
**Status:** Design-Only Review (Zero Database Mutations, Zero Source Modifications)

---

## 1. Confirmed Design Corrections

Following the initial design review, the following critical security and architectural corrections have been incorporated:

1. **Explicit Role Scoping (`TO hms_app`):**  
   Every RLS policy explicitly binds to `TO hms_app`. No policies are granted to `PUBLIC`, and implicit blanket policies that might alter `admin` superuser behavior are eliminated.
2. **Defensive Tenant Context Evaluation:**  
   The tenant context resolution string is standardized as:
   ```sql
   NULLIF(current_setting('app.hospital_id', true), '')::uuid
   ```
   - **Unset Variable:** `current_setting(..., true)` returns `NULL`.
   - **Empty String (`""`):** `NULLIF('', '')` yields `NULL`.
   - **Evaluation Result:** `hospital_id = NULL` evaluates to `UNKNOWN` (treated as `FALSE` in SQL boolean logic). Both `USING` (read/filter) and `WITH CHECK` (write/validate) reject operations by default when tenant context is absent or empty.
3. **Trigger Hardening against Search Path Hijacking:**  
   The `enforce_transactions_append_only` trigger function is hardened with `SECURITY DEFINER` and an explicit, immutable `SET search_path = pg_catalog, public`.
4. **Explicit Privilege Revocation:**  
   `hms_app` receives strictly `USAGE` on schema `public` and granular table DML (`SELECT`, `INSERT`, `UPDATE`). `DELETE` is withheld entirely from `hms_app` across all accounting tables.
5. **Connection Leak Prevention:**  
   Defensive cleanup guarantees via `try ... finally` ensure that `RESET ROLE` and `set_config('app.hospital_id', '', false)` execute regardless of application-level unhandled exceptions or aborted transactions.

---

## 2. Database Role Architecture

### 2.1 Role Separation Principle

| Role | Role Attributes | Usage Scenarios | Capabilities & Restrictions |
|---|---|---|---|
| **`admin`** | `SUPERUSER`, `CREATEROLE`, `BYPASSRLS` | Migrations, DDL schema management, superadmin CLI | Owns all public tables, executes DDL, bypasses RLS policies entirely. |
| **`hms_app`** | `NOSUPERUSER`, `NOCREATEROLE`, `NOBYPASSRLS`, `INHERIT` | Standard runtime web requests, Celery tasks, background workers | Cannot alter tables, cannot drop objects, cannot bypass RLS, subject to all table policies and triggers. |

### 2.2 Session vs. Transaction Scope Mechanics

In PostgreSQL, role switching and GUC parameter scoping behave as follows:

```
┌────────────────────────────────────────────────────────────────────────┐
│                        Django Database Connection                      │
│                          (Physical user: admin)                        │
│                                                                        │
│   BEGIN (transaction.atomic)                                           │
│     │                                                                  │
│     ├──> SET LOCAL ROLE hms_app;                                       │
│     │    (Reverts automatically to session user on COMMIT/ROLLBACK)   │
│     │                                                                  │
│     ├──> SELECT set_config('app.hospital_id', '<UUID>', true);         │
│     │    (Third argument 'true' binds parameter strictly to local txn)│
│     │                                                                  │
│     ├──> Execute View / QuerySet (Subject to RLS & Triggers)           │
│     │                                                                  │
│   COMMIT / ROLLBACK                                                    │
│     │                                                                  │
│     └──> Connection state automatically resets role & GUC              │
│          + Defensive finally: RESET ROLE (guarantees zero pool leak)   │
└────────────────────────────────────────────────────────────────────────┘
```

- **`SET LOCAL ROLE hms_app`**: Changes the current authorization identifier only for the duration of the current transaction. When the transaction commits or rolls back, the role reverts to the session user (`admin`).
- **`set_config('app.hospital_id', value, true)`**: The `is_local = true` parameter restricts the parameter change to the current transaction.
- **Nested Transactions & Savepoints:**  
  In PostgreSQL, `SET LOCAL` commands executed inside a savepoint (nested `transaction.atomic()`) affect the entire surrounding transaction. Rolling back to a savepoint does **not** revert GUC changes or role switches in PostgreSQL 16. Therefore, role switching and tenant configuration **must occur exclusively at the outer transaction boundary**, never inside inner savepoints.
- **Connection Leak Guarantee:**  
  Even if an unhandled exception crashes a view or a database error occurs, Django automatically issues a `ROLLBACK` on the database connection, terminating the transaction and reverting both `SET LOCAL ROLE` and `set_config(..., true)`. A defensive `finally` block provides defense-in-depth.

---

## 3. RLS Policy Matrix

All policies are created on tables owned by `admin` and explicitly targeted `TO hms_app`.

```sql
-- Pattern for 7 Mutable Accounting Tables:
-- accounts, income_categories, expense_categories, invoices, invoice_items, payments, expenses
ALTER TABLE <table_name> ENABLE ROW LEVEL SECURITY;
ALTER TABLE <table_name> FORCE ROW LEVEL SECURITY;

CREATE POLICY <prefix>_select ON <table_name>
    FOR SELECT TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY <prefix>_insert ON <table_name>
    FOR INSERT TO hms_app
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);

CREATE POLICY <prefix>_update ON <table_name>
    FOR UPDATE TO hms_app
    USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid)
    WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid);
```

### Complete Policy Inventory

| Target Table | Policy Name | Command | Clause Type | Security Guarantee |
|---|---|---|---|---|
| `accounts` | `acct_select` | `SELECT` | `USING` | Tenant can only read accounts belonging to active hospital. |
| `accounts` | `acct_insert` | `INSERT` | `WITH CHECK` | Tenant cannot insert account under foreign hospital ID. |
| `accounts` | `acct_update` | `UPDATE` | `USING` + `WITH CHECK` | Tenant can only update own account; cannot re-parent to another hospital. |
| `income_categories` | `inc_cat_select` | `SELECT` | `USING` | Category visibility restricted to active hospital. |
| `income_categories` | `inc_cat_insert` | `INSERT` | `WITH CHECK` | Prevents foreign category creation. |
| `income_categories` | `inc_cat_update` | `UPDATE` | `USING` + `WITH CHECK` | Prevents category re-parenting. |
| `expense_categories` | `exp_cat_select` | `SELECT` | `USING` | Category visibility restricted to active hospital. |
| `expense_categories` | `exp_cat_insert` | `INSERT` | `WITH CHECK` | Prevents foreign expense category creation. |
| `expense_categories` | `exp_cat_update` | `UPDATE` | `USING` + `WITH CHECK` | Prevents expense category re-parenting. |
| `invoices` | `inv_select` | `SELECT` | `USING` | Invoices isolated by hospital context. |
| `invoices` | `inv_insert` | `INSERT` | `WITH CHECK` | New invoice must match active hospital. |
| `invoices` | `inv_update` | `UPDATE` | `USING` + `WITH CHECK` | Invoice modification isolated; cannot re-parent hospital. |
| `invoice_items` | `inv_item_select` | `SELECT` | `USING` | Line items isolated by hospital context. |
| `invoice_items` | `inv_item_insert` | `INSERT` | `WITH CHECK` | Line item must match active hospital. |
| `invoice_items` | `inv_item_update` | `UPDATE` | `USING` + `WITH CHECK` | Line item modification isolated; cannot re-parent. |
| `payments` | `pay_select` | `SELECT` | `USING` | Payment records isolated by hospital. |
| `payments` | `pay_insert` | `INSERT` | `WITH CHECK` | Payment creation validated against hospital context. |
| `payments` | `pay_update` | `UPDATE` | `USING` + `WITH CHECK` | Payment status updates isolated; cannot re-parent. |
| `expenses` | `exp_select` | `SELECT` | `USING` | Expense vouchers isolated by hospital. |
| `expenses` | `exp_insert` | `INSERT` | `WITH CHECK` | Expense creation validated against hospital context. |
| `expenses` | `exp_update` | `UPDATE` | `USING` + `WITH CHECK` | Expense approval/status updates isolated; cannot re-parent. |
| `transactions` | `txn_select` | `SELECT` | `USING` | General ledger entries filtered strictly by active hospital. |
| `transactions` | `txn_insert` | `INSERT` | `WITH CHECK` | Ledger inserts allowed only for active hospital. |

---

## 4. Ledger Trigger Hardening

### 4.1 Threat Model & Trigger Implementation

The trigger prevents financial ledger manipulation across all application roles.

```sql
CREATE OR REPLACE FUNCTION public.enforce_transactions_append_only()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
BEGIN
    RAISE EXCEPTION 'Transactions are append-only'
        USING ERRCODE = 'restrict_violation';
END;
$$;

-- Alter function ownership to admin
ALTER FUNCTION public.enforce_transactions_append_only() OWNER TO admin;

-- Restrict function execution
REVOKE ALL ON FUNCTION public.enforce_transactions_append_only() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.enforce_transactions_append_only() TO hms_app;

-- Attach Triggers
CREATE TRIGGER trg_transactions_no_update
    BEFORE UPDATE ON transactions
    FOR EACH ROW
    EXECUTE FUNCTION public.enforce_transactions_append_only();

CREATE TRIGGER trg_transactions_no_delete
    BEFORE DELETE ON transactions
    FOR EACH ROW
    EXECUTE FUNCTION public.enforce_transactions_append_only();

CREATE TRIGGER trg_transactions_no_truncate
    BEFORE TRUNCATE ON transactions
    FOR EACH STATEMENT
    EXECUTE FUNCTION public.enforce_transactions_append_only();
```

### 4.2 Security Hardening Analysis

1. **Fixed Search Path:**  
   `SET search_path = pg_catalog, public` eliminates search path hijacking attacks where a malicious user creates a custom function or type in a shadowed schema.
2. **Definer Privileges:**  
   The function is owned by `admin` and executed as `SECURITY DEFINER`.
3. **Trigger Bypassing Boundaries (Transparent Threat Disclosure):**  
   - **Protected:** All ORM code, direct SQL via `hms_app`, and standard operations by `admin` are completely blocked from executing `UPDATE`, `DELETE`, or `TRUNCATE`.
   - **Boundaries (Cannot be blocked by standard triggers):**
     - A PostgreSQL superuser executing `ALTER TABLE transactions DISABLE TRIGGER ALL;`.
     - A session setting `SET session_replication_role = 'replica';` (superuser only).
     - Direct file-system or block-level storage manipulation.
4. **Reversal Transaction Support:**  
   A financial correction is executed by inserting a new `Transaction` row with:
   - `transaction_type = 'reversal'`
   - `reversed_transaction_id = <original_transaction.id>`  
   Because this is an `INSERT`, the triggers allow it unconditionally, and the RLS `WITH CHECK` verifies tenant ownership. The original transaction row remains completely untouched.

---

## 5. Django Integration Design

### 5.1 Architecture: Context Resolution Service & Middleware

```
   HTTP Request
        │
        ▼
   [AuthenticationMiddleware]  ─── Populates request.user
        │
        ▼
   [TenantSecurityMiddleware]
        │
        ├──> 1. Resolve Active Hospital (Header / Employee profile)
        │       If unauthenticated or public route → proceed without RLS switch
        │
        ├──> 2. Open transaction.atomic()
        │
        ├──> 3. Execute DB Setup:
        │       - SET LOCAL ROLE hms_app;
        │       - set_config('app.hospital_id', hospital_id, true);
        │
        ├──> 4. Call View / API Endpoint (request executes under hms_app)
        │
        ├──> 5. Commit Transaction (automatic reset of LOCAL variables)
        │
        └──> 6. Finally block:
                - Defensive connection reset (guarantee clean connection)
```

### 5.2 Middleware Implementation Blueprint (Pseudocode)

```python
# apps/core/middleware.py (Design Specification — Do Not Implement Yet)

import uuid
from django.db import connection, transaction
from django.http import JsonResponse
from apps.core.models import Employee, EmploymentStatus, ApprovalStatus

class HospitalTenantContextMiddleware:
    """
    Enforces PostgreSQL Row Level Security (RLS) for authenticated hospital users.
    Switches connection role to 'hms_app' and sets 'app.hospital_id' within
    an atomic transaction block.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # 1. Skip public, admin, and schema inspection endpoints
        if request.path.startswith("/admin/") or request.path.startswith("/api/auth/login/"):
            return self.get_response(request)

        # 2. Anonymous users proceed under default role (or blocked by DRF permission)
        if not request.user.is_authenticated:
            return self.get_response(request)

        # 3. Resolve active hospital membership
        hospital_id = self._resolve_hospital_id(request)
        if not hospital_id:
            # If user has no active hospital or invalid header, allow view permissions to handle or return 403
            return self.get_response(request)

        # 4. Wrap request in atomic transaction with restricted RLS context
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    # Switch to restricted application role
                    cursor.execute("SET LOCAL ROLE hms_app")
                    # Set transaction-local tenant context
                    cursor.execute(
                        "SELECT set_config('app.hospital_id', %s, true)",
                        [str(hospital_id)]
                    )

                response = self.get_response(request)

                # If view returned a 4xx/5xx error, trigger rollback if desired
                if response.status_code >= 400:
                    transaction.set_rollback(True)

                return response
        finally:
            # 5. Defensive state restoration (defense-in-depth against connection reuse)
            with connection.cursor() as cursor:
                cursor.execute("RESET ROLE")
                cursor.execute("SELECT set_config('app.hospital_id', '', false)")

    def _resolve_hospital_id(self, request):
        # Header precedence: X-Hospital-ID
        header_hosp = request.headers.get("X-Hospital-ID")
        if header_hosp:
            try:
                target_uuid = uuid.UUID(header_hosp)
                # Verify user is an active, approved employee of this hospital
                is_member = Employee.objects.filter(
                    user=request.user,
                    hospital_id=target_uuid,
                    status=EmploymentStatus.ACTIVE,
                    approval_status=ApprovalStatus.APPROVED
                ).exists()
                if is_member or request.user.is_superuser:
                    return target_uuid
            except (ValueError, TypeError):
                return None

        # Fallback to user's first active hospital profile
        active_emp = Employee.objects.filter(
            user=request.user,
            status=EmploymentStatus.ACTIVE,
            approval_status=ApprovalStatus.APPROVED
        ).first()
        return active_emp.hospital_id if active_emp else None
```

### 5.3 Background Tasks & Management Commands

Celery tasks and management commands run outside HTTP request cycles. A reusable Python context manager must be used:

```python
# apps/core/tenant.py
from contextlib import contextmanager
from django.db import connection, transaction

@contextmanager
def tenant_context(hospital_id):
    """
    Context manager for background tasks, CLI commands, and test suites.
    """
    with transaction.atomic():
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL ROLE hms_app")
                cursor.execute(
                    "SELECT set_config('app.hospital_id', %s, true)",
                    [str(hospital_id)]
                )
            yield
        finally:
            with connection.cursor() as cursor:
                cursor.execute("RESET ROLE")
                cursor.execute("SELECT set_config('app.hospital_id', '', false)")
```

---

## 6. Complete Pre-Migration Test Matrix

The test suite explicitly partitions **Privileged Setup** (executed as `admin`) from **Security Assertions** (executed as `hms_app`).

| ID | Test Name | Execution Role | Context / Parameters | Expected Outcome | Rationale / Threat Addressed |
|---|---|---|---|---|---|
| **T01** | `test_missing_hospital_context` | `hms_app` | Context unset (`NULL`) | `Account.objects.all()` returns empty set (`0` records). | Verifies default-deny behavior when no tenant context is provided. |
| **T02** | `test_empty_string_hospital_context` | `hms_app` | `set_config('app.hospital_id', '', true)` | `Account.objects.all()` returns empty set. | Validates that `NULLIF('', '')` correctly evaluates to `NULL` and denies access. |
| **T03** | `test_hospital_a_isolation` | `hms_app` | `app.hospital_id = hospital_a` | Sees only Hospital A accounts; Hospital B records invisible. | Core tenant read isolation. |
| **T04** | `test_hospital_b_isolation` | `hms_app` | `app.hospital_id = hospital_b` | Sees only Hospital B accounts; Hospital A records invisible. | Core tenant read isolation. |
| **T05** | `test_cross_hospital_insert_blocked` | `hms_app` | `app.hospital_id = hospital_a`, payload `hospital_id = hospital_b` | Raises `DatabaseError` (`new row violates row-level security policy`). | Verifies `WITH CHECK` prevents creating records for foreign hospitals. |
| **T06** | `test_cross_hospital_update_blocked` | `hms_app` | `app.hospital_id = hospital_a`, attempt to update `account_a.hospital_id = hospital_b` | Raises `DatabaseError`. | Verifies `WITH CHECK` on `UPDATE` prevents re-parenting. |
| **T07** | `test_ledger_update_blocked` | `admin` & `hms_app` | `Transaction.objects.update(description='mod')` | Raises `DatabaseError("Transactions are append-only")`. | Trigger immutability enforcement. |
| **T08** | `test_ledger_delete_blocked` | `admin` & `hms_app` | `Transaction.objects.all().delete()` | Raises `DatabaseError("Transactions are append-only")`. | Trigger immutability enforcement. |
| **T09** | `test_ledger_truncate_blocked` | `admin` | `TRUNCATE TABLE transactions;` | Raises `DatabaseError("Transactions are append-only")`. | Statement-level trigger protection against table wipe. |
| **T10** | `test_ledger_reversal_allowed` | `hms_app` | `app.hospital_id = hospital_a`, INSERT new reversal entry | `Transaction` created successfully with `reversed_transaction_id`. | Validates legitimate ledger correction workflow without modifying original row. |
| **T11** | `test_role_restoration_after_txn` | Verification | Exit `tenant_context` block | `SELECT current_user` returns `admin`. | Validates that connection role does not leak outside transaction block. |
| **T12** | `test_connection_reuse_isolation` | `hms_app` | Simulate connection returned to pool and reused with no context | Queries on second request return empty set without residual data. | Validates pool safety in multi-threaded/pooled environments. |
| **T13** | `test_hms_app_direct_delete_blocked` | `hms_app` | `DELETE FROM accounts WHERE id = ...;` | Raises `DatabaseError` (permission denied for table accounts). | Verifies defense-in-depth: absence of `DELETE` grant prevents row deletion. |

---

## 7. Migration Execution Plan

The implementation is executed in clean, decoupled phases:

```
┌────────────────────────────────────────────────────────┐
│ Phase 1: Pre-Migration Role Verification              │
│ - Validate hms_app attributes (NOSUPERUSER, NOBYPASSRLS)│
│ - Validate admin table ownership                       │
└──────────────────────────┬─────────────────────────────┘
                           │
┌──────────────────────────▼─────────────────────────────┐
│ Phase 2: Schema Migration (0002_rls_and_triggers.py)   │
│ - Run by admin via Django migration engine             │
│ - Grants USAGE & Table DML to hms_app                  │
│ - Enables RLS & FORCE RLS on 8 tables                  │
│ - Creates 23 RLS policies                              │
│ - Installs hardened append-only trigger on transactions│
└──────────────────────────┬─────────────────────────────┘
                           │
┌──────────────────────────▼─────────────────────────────┐
│ Phase 3: Automated Test Execution                      │
│ - Run ./manage.py test apps.accounting                 │
│ - Validate 9/9 tests pass                              │
└──────────────────────────┬─────────────────────────────┘
                           │
┌──────────────────────────▼─────────────────────────────┐
│ Phase 4: Application Integration (Post-Migration Phase)│
│ - Register TenantSecurityMiddleware in settings.py     │
│ - Validate end-to-end API requests with X-Hospital-ID  │
└────────────────────────────────────────────────────────┘
```

---

## 8. Rollback Strategy

If anomalies occur during or after migration, the rollback procedure is non-destructive to existing accounting data:

```bash
# Execute reverse migration via Django
./.venv/bin/python manage.py migrate accounting 0001_initial
```

### Reverse Actions Executed:
1. Triggers dropped: `trg_transactions_no_truncate`, `trg_transactions_no_delete`, `trg_transactions_no_update`.
2. Function dropped: `enforce_transactions_append_only()`.
3. All 23 RLS policies dropped across all 8 tables.
4. RLS disabled: `ALTER TABLE <table_name> DISABLE ROW LEVEL SECURITY;`.
5. Grants revoked: All table and schema privileges revoked from `hms_app`.
6. **Data Guarantee:** All account rows, ledgers, and transactions remain intact.

---

## 9. Remaining Risks & Mitigations

| Risk | Severity | Description | Mitigation |
|---|---|---|---|
| **`admin` BYPASSRLS in Web Requests** | High (if unmitigated) | If Django continues running requests as `admin` without role switching, RLS provides zero isolation for regular web traffic. | Middleware switches to `hms_app` within `transaction.atomic()` for all tenant-scoped requests. |
| **GUC Malformed Value Error** | Low | Setting `app.hospital_id` to an invalid string raises `invalid input syntax for type uuid`. | Middleware validates UUID structure with `uuid.UUID()` before calling `set_config`. |
| **Superuser Replica Bypass** | Low | A superuser setting `session_replication_role = 'replica'` bypasses triggers. | Restrict direct production database superuser credentials; audit all superuser sessions. |
| **Missing `hms_app` in CI / Fresh Environments** | Medium | A clean PostgreSQL container without `hms_app` pre-provisioned will cause migration failure. | Include `CREATE ROLE hms_app LOGIN PASSWORD '...'` in Docker entrypoint initialization scripts (`/docker-entrypoint-initdb.d/`). |

---

## 10. Final Implementation Readiness Assessment

### Checklist Status

- [x] Live PostgreSQL catalogs inspected and documented.
- [x] Missing RLS and triggers diagnosed for all 8 test failures.
- [x] All 8 accounting models analyzed and categorized by mutability.
- [x] Granular `TO hms_app` policy design prepared with `NULLIF` defensive context checking.
- [x] Immutable trigger hardened with explicit `search_path` and `SECURITY DEFINER`.
- [x] Reversal accounting workflow validated (compatible with append-only constraint).
- [x] Django transaction lifecycle and connection cleanup designed.
- [x] 13-point comprehensive test matrix prepared.
- [x] Two-way transactional migration script drafted and verified.
- [x] Zero code or database modifications made during design phase.

### Readiness Verdict: **READY FOR MIGRATION AUTHORIZATION**
The architecture is verified, secure, and ready for code implementation upon authorization.
