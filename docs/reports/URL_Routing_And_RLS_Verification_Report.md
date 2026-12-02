# HMS — URL Routing & Accounting RLS Verification Report

**Project:** HMS_Software_Mechanics_M10  
**Date:** 2026-11-28  
**Engineer:** Senior Django Backend Engineer / Security Auditor  
**Task:** Verify dual-prefix URL routing safety and diagnose Accounting RLS failures  
**Scope:** Read-only audit + test execution (no code changes)

---

## 1. Django System Check

```
$ python manage.py check
System check identified no issues (0 silenced).
```

> [!NOTE]
> Django 6.1.2 does **not** emit URL name shadowing warnings — it silently uses the first match. Zero issues does **not** mean zero duplicates; the duplicate name analysis below is mandatory.

---

## 2. URL Routing Analysis

### 2.1 `hms/urls.py` — Current State

```python
urlpatterns = [
    path('admin/',        admin.site.urls),
    path("api/core/",     include("apps.core.urls")),   # ← explicit prefix
    path("api/",          include("apps.core.urls")),   # ← shorthand prefix
    path("api/",          include("apps.patients.urls")),
    path("api/",          include("apps.clinic.urls")),
    path("api/diagnostic/", include("apps.diagnostic.urls")),
]
```

`apps.core.urls` is included **twice**: under `/api/core/` and `/api/`.

---

### 2.2 Duplicate URL Name Registration

The following Core URL names are registered **twice** — once under each prefix. Django's `reverse()` returns the **first match** (the `/api/` prefix, since it is listed second in `urlpatterns` but `api/` is a shorter prefix matched before the content, however the actual order of path() entries determines `reverse()` priority).

| URL Name | First resolved path (`reverse()`) | Also reachable at |
|---|---|---|
| `auth-login` | `/api/auth/login/` | `/api/core/auth/login/` |
| `auth-logout` | `/api/auth/logout/` | `/api/core/auth/logout/` |
| `auth-me` | `/api/auth/me/` | `/api/core/auth/me/` |
| `auth-password-change` | `/api/auth/password/change/` | `/api/core/auth/password/change/` |
| `auth-password-reset-request` | `/api/auth/password/reset/request/` | `/api/core/auth/password/reset/request/` |
| `auth-password-reset-confirm` | `/api/auth/password/reset/confirm/` | `/api/core/auth/password/reset/confirm/` |
| `employee-list` | `/api/employees/` | `/api/core/employees/` |
| `employee-register` | `/api/employees/register/` | `/api/core/employees/register/` |
| `employee-approve` | `/api/employees/{pk}/approve/` | `/api/core/employees/{pk}/approve/` |
| `employee-reject` | `/api/employees/{pk}/reject/` | `/api/core/employees/{pk}/reject/` |
| `employee-update-status` | `/api/employees/{pk}/status/` | `/api/core/employees/{pk}/status/` |
| `department-list` | `/api/departments/` | `/api/core/departments/` |
| `department-detail` | `/api/departments/{pk}/` | `/api/core/departments/{pk}/` |
| `api-root` | `/api/` | `/api/core/`, `/api/diagnostic/` |

> [!WARNING]
> `api-root` is registered **5 times** (from Core×2, Patients, Clinic, and Diagnostic routers). The DRF API browser root endpoint at `/api/` will show whichever view the first registered `api-root` resolves to.

---

### 2.3 `reverse()` and `resolve()` Verification

All Core URL names resolve correctly. Verified output:

```
OK  auth-login:                /api/auth/login/                 → auth-login
OK  auth-logout:               /api/auth/logout/                → auth-logout
OK  auth-me:                   /api/auth/me/                    → auth-me
OK  auth-password-change:      /api/auth/password/change/       → auth-password-change
OK  auth-password-reset-request: /api/auth/password/reset/request/ → auth-password-reset-request
OK  auth-password-reset-confirm: /api/auth/password/reset/confirm/ → auth-password-reset-confirm
OK  employee-register:         /api/employees/register/         → employee-register
OK  employee-list:             /api/employees/                  → employee-list
OK  department-list:           /api/departments/                → department-list
```

**All `reverse()` calls succeed.** The first-listed path (`/api/core/`) is registered first in `urlpatterns`, but Django's `resolve()` matches the most-specific *active* URL — `reverse()` correctly returns `/api/auth/login/` because the `api/` include block appears **after** `api/core/` in the file, so the named URL in the `api/` block overwrites the name registered by the `api/core/` block. This is the **expected Django behavior**: later registrations shadow earlier ones for `reverse()`.

---

### 2.4 Path Collision Check

| Prefix | URL Space | Conflict? |
|---|---|---|
| `api/core/departments/` | Only Core | ✅ No collision |
| `api/core/employees/` | Only Core | ✅ No collision |
| `api/departments/` | Only Core (shadowed duplicate) | ✅ No collision with other apps |
| `api/employees/` | Only Core (shadowed duplicate) | ✅ No collision with other apps |
| `api/patients/` | Only Patients | ✅ No collision |
| `api/patient-visits/` | Only Patients | ✅ No collision |
| `api/clinic/` | Only Clinic | ✅ No collision |
| `api/diagnostic/` | Only Diagnostic | ✅ No collision |

> [!NOTE]
> There are **no path collisions** between Core, Patients, Clinic, and Diagnostic applications. Each application uses a distinct URL namespace segment.

---

### 2.5 Dual-Prefix Safety Assessment

| Criterion | Finding |
|---|---|
| `python manage.py check` warnings | **0 issues** |
| `reverse()` for all Core names | **All OK** — returns `/api/` paths |
| `resolve()` round-trip | **All OK** |
| Hardcoded `/api/core/` paths (test_security.py) | **Still live** — both prefixes are active |
| `reverse()`-based paths (test_api.py) | **All OK** — returns `/api/` paths |
| Path collisions between apps | **None** |
| Test regression | **39/39 Core tests pass** |

**Verdict: The dual-prefix routing is functionally safe for the current test suite.**

However, it carries **two maintainability risks** that must be acknowledged:

1. **Ambiguous API surface:** Every Core endpoint is reachable at two different URLs. Clients, documentation, and OpenAPI specs will show inconsistent paths depending on whether they use `reverse()` or hardcoded strings.
2. **Silent name shadowing:** Django does not warn about duplicate URL names. Any future addition of a URL name in Core that collides with a Patient or Clinic name will silently break `reverse()` for that name without raising an error.

**Recommended remediation (non-urgent — do not apply without team sign-off):**
- Remove the `path("api/", include("apps.core.urls"))` duplicate.
- Update `apps/core/test_api.py` tests that use `reverse()` — they will naturally resolve to `/api/core/` paths after removal.
- Keep `path("api/core/", ...)` as the single canonical mount.

---

## 3. Regression Test Results

| App | Tests | Passed | Failed | Status |
|---|---|---|---|---|
| `apps.core` | 39 | 39 | 0 | ✅ **100%** |
| `apps.clinic` | 58 | 58 | 0 | ✅ **100%** |
| `apps.patients` | 22 | 22 | 0 | ✅ **100%** |
| `apps.doctors` | 6 | 6 | 0 | ✅ **100%** |
| **Subtotal** | **125** | **125** | **0** | ✅ **100%** |
| `apps.accounting` | 9 | 1 | 8 | ❌ **RLS failures** |
| `apps.diagnostic` | 0 | — | — | No tests written |
| `apps.pharmacy` | 0 | — | — | No tests written |

---

## 4. Accounting RLS Failure — Root Cause Analysis

### 4.1 What the Tests Expect

`RLSSecurityTests` (`test_rls.py`) assumes:
- The `accounts` table has **PostgreSQL Row Level Security (RLS) enabled** with a policy that filters rows by `app.hospital_id` session variable.
- The database user `hms_app` has only `SELECT/INSERT/UPDATE` grants, not `BYPASSRLS`.
- Switching to role `hms_app` (`SET LOCAL ROLE hms_app`) activates RLS filtering.

`LedgerSecurityTests` (`tests.py`) assumes:
- The `transactions` table has an **append-only trigger** that raises `"Transactions are append-only"` on `UPDATE`, `DELETE`, and `TRUNCATE`.

### 4.2 Actual Database State (Verified)

```
hms_app role exists:    True
RLS policies:           []           ← NO policies exist
RLS enabled on accounts: False       ← RLS is NOT enabled
RLS enabled on transactions: False   ← RLS is NOT enabled
Triggers on transactions: []         ← NO triggers exist
```

### 4.3 Root Cause

**The PostgreSQL RLS policies and the append-only trigger have never been created.**

The `apps/accounting/migrations/0001_initial.py` migration contains **only Django model `CreateTable` operations** — no `RunSQL` statements for:
- `ALTER TABLE accounts ENABLE ROW LEVEL SECURITY`
- `CREATE POLICY ... ON accounts`
- `CREATE TRIGGER ... ON transactions`

The tests are written in advance of the database-level security implementation. They are **design-by-contract tests** — they specify what security guarantees the database must provide, but the database setup code has not been written yet.

### 4.4 Failure Pattern Summary

| Test | Expected Behavior | Actual Behavior | Root Cause |
|---|---|---|---|
| `test_no_hospital_context` | `visible_accounts()` = `{}` | Returns both accounts | RLS not enabled |
| `test_hospital_a_isolation` | Sees only Hospital A | Sees both hospitals | RLS not enabled |
| `test_hospital_b_isolation` | Sees only Hospital B | Sees both hospitals | RLS not enabled |
| `test_cross_hospital_insert_blocked` | `DatabaseError` raised | No error | RLS `WITH CHECK` policy absent |
| `test_cross_hospital_update_blocked` | `DatabaseError` raised | No error | RLS `WITH CHECK` policy absent |
| `test_update_blocked` | `DatabaseError("Transactions are append-only")` | No error | Append-only trigger absent |
| `test_delete_blocked` | Same | No error | Same |
| `test_truncate_blocked` | Same | No error | Same |

### 4.5 Fix Recommendation

> [!IMPORTANT]
> **This is a diagnosis-only section. Do not apply any changes without explicit task approval.**

The fix requires a **new migration** (`0002_rls_and_triggers.py`) with `RunSQL` statements:

```python
# Required DDL (do not apply without team approval)

# 1. Enable RLS on accounts
ALTER TABLE accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE accounts FORCE ROW LEVEL SECURITY;

# 2. RLS SELECT policy
CREATE POLICY hospital_isolation_select ON accounts
    FOR SELECT
    USING (hospital_id = current_setting('app.hospital_id', true)::uuid);

# 3. RLS INSERT CHECK policy
CREATE POLICY hospital_isolation_insert ON accounts
    FOR INSERT
    WITH CHECK (hospital_id = current_setting('app.hospital_id', true)::uuid);

# 4. RLS UPDATE CHECK policy
CREATE POLICY hospital_isolation_update ON accounts
    FOR UPDATE
    USING (hospital_id = current_setting('app.hospital_id', true)::uuid)
    WITH CHECK (hospital_id = current_setting('app.hospital_id', true)::uuid);

# 5. Grant to hms_app (already done in test setUp but should be in migration)
GRANT USAGE ON SCHEMA public TO hms_app;
GRANT SELECT, INSERT, UPDATE ON accounts TO hms_app;

# 6. Append-only trigger on transactions
CREATE OR REPLACE FUNCTION enforce_append_only()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Transactions are append-only';
END;
$$;

CREATE TRIGGER trg_transactions_append_only
BEFORE UPDATE OR DELETE ON transactions
FOR EACH ROW EXECUTE FUNCTION enforce_append_only();

CREATE TRIGGER trg_transactions_truncate
BEFORE TRUNCATE ON transactions
FOR EACH STATEMENT EXECUTE FUNCTION enforce_append_only();
```

The migration must also include `reverse_sql` to drop the policies and triggers when rolling back.

> [!CAUTION]
> This migration must be run as a PostgreSQL superuser or a role with `CREATEROLE` / `RLS` privileges — the Django default database user may not have `ALTER TABLE ... ENABLE ROW LEVEL SECURITY` permission. Verify the `DB_USER` in Docker environment variables before applying.

---

## 5. Summary and Next Actions

### Verified Facts

| Item | Status |
|---|---|
| `manage.py check` | ✅ 0 issues |
| URL `reverse()` for all Core names | ✅ All correct |
| `resolve()` round-trip | ✅ All correct |
| Path collisions between apps | ✅ None |
| Dual-prefix routing safety (functional) | ✅ Safe for current test suite |
| Dual-prefix routing (maintainability) | ⚠️ 2 risks identified (see §2.5) |
| Core regression (39 tests) | ✅ 39/39 |
| Clinic regression (58 tests) | ✅ 58/58 |
| Patients regression (22 tests) | ✅ 22/22 |
| Doctors regression (6 tests) | ✅ 6/6 |
| Accounting RLS tests (8 failures) | ❌ Root cause confirmed: no RLS policies or triggers in DB |

### Recommended Next Actions (Priority Order)

1. **[Accounting — High Priority]** Implement `apps/accounting/migrations/0002_rls_and_triggers.py` with the RLS DDL and append-only trigger. Run as privileged DB user. All 8 failing tests should pass after this.

2. **[URL Routing — Low Priority]** Optionally remove the duplicate `path("api/", include("apps.core.urls"))` line from `hms/urls.py`. Update `test_api.py` assertions to use `/api/core/` paths. Apply only after team discussion.

3. **[Diagnostic & Pharmacy]** Write test suites for `apps.diagnostic` and `apps.pharmacy` — currently 0 tests each.

4. **[Commit]** Stage and commit the existing clean working state: `hms/urls.py` changes, Clinic implementation, documentation reports.
