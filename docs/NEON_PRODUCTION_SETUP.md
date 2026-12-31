# HMS Software Mechanics M10 — Neon PostgreSQL Production Database Setup

Beginner-friendly, zero-secret runbook for setting up and migrating the **Neon PostgreSQL** production database.

| Item | Value |
| --- | --- |
| **Provider** | Neon PostgreSQL (`18.7`) |
| **Neon Project** | `hms-project` |
| **Branch** | `production` |
| **Region** | Singapore |
| **Database** | `neondb` |
| **Database User** | `neondb_owner` |
| **Connection Type** | **Direct connection ONLY** (never `-pooler`) |
| **Python / Django / Driver** | Python `3.14.10` (`../.venv/bin/python`) / Django `6.1.2` / `psycopg 3.3.9` |

> **Important Existing Facts:**
> - `hms_app` already exists and `GRANT hms_app TO neondb_owner WITH SET TRUE` has already been run. **Do NOT recreate `hms_app`.**
> - **Do NOT modify or overwrite `backend/.env`** — it holds local development settings only.
> - **Never** paste database passwords or `DJANGO_SECRET_KEY` into chat, Git, docs, or shell command history.

---

## 1. Direct Connection Rule (Never Use `-pooler`)

In the Neon Console, copy the **Direct connection** hostname (it must **NOT** contain `-pooler`):
- ✅ Correct format: `ep-xxxx-xxxx.ap-southeast-1.aws.neon.tech`
- ❌ Wrong format: `ep-xxxx-xxxx-pooler.ap-southeast-1.aws.neon.tech`

Why Direct is required:
- `backend/apps/accounting/rls.py` executes `SET LOCAL ROLE hms_app`, `set_config('app.hospital_id', ..., true)`, and `RESET ROLE` inside `transaction.atomic()`.
- Appointment booking uses `pg_advisory_xact_lock`.
- Schema migrations and `pg_dump`/`pg_restore` require a direct connection.

---

## 2. Required Production Environment Variables (Session-Only)

Run the following in your own **bash terminal** from the repository root (`HMS_Software_Mechanics_M10/`). These variables stay only in your current shell session and **never** touch `backend/.env` or Git:

```bash
cd backend

export DJANGO_ENV=production
export DJANGO_DEBUG=false
export DJANGO_SECRET_KEY="$(../.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(64))')"
export DJANGO_ALLOWED_HOSTS="localhost,127.0.0.1"
export DJANGO_CSRF_TRUSTED_ORIGINS="https://placeholder.invalid"

export POSTGRES_DB="neondb"
export POSTGRES_USER="neondb_owner"
export POSTGRES_PORT="5432"
export POSTGRES_SSLMODE="require"
export POSTGRES_CONN_MAX_AGE="0"
export POSTGRES_CONNECT_TIMEOUT="15"

# Temporary flag ONLY for migration/management commands before Cloudflare R2 is configured.
# Do NOT use this for long-term live production uploads.
export DJANGO_ALLOW_EPHEMERAL_MEDIA="true"

# Enter Neon Direct hostname (no -pooler, no https://, no trailing slash)
read -rp "Neon DIRECT host: " POSTGRES_HOST
export POSTGRES_HOST

# Safety check: abort immediately if pooled hostname was entered
if [[ "$POSTGRES_HOST" == *"-pooler"* ]]; then
  echo "ERROR: Pooled hostname detected! Copy the DIRECT hostname from Neon."
  unset POSTGRES_HOST
fi

# Secure hidden password prompt (not echoed, not saved to shell history)
read -rs -p "Neon DB password for neondb_owner: " POSTGRES_PASSWORD
export POSTGRES_PASSWORD
echo
```

> **Note on `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`:**
> The temporary values above are used **only** so Django management/migration commands pass production validation cleanly. On Koyeb, you will configure a permanent `DJANGO_SECRET_KEY`, your real Koyeb backend hostname in `DJANGO_ALLOWED_HOSTS`, and your real Vercel HTTPS origin in `DJANGO_CSRF_TRUSTED_ORIGINS`.

---

## 3. Phase 3 & 4 — Pre-Migration Connectivity & RLS Verification

Run these strictly **read-only** checks before any migration:

### 3A. Verify Connectivity, Empty DB, `hms_app` Role & `SET LOCAL ROLE`
```bash
../.venv/bin/python -c "
import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'hms.settings')
django.setup()
from django.db import connection, transaction

with connection.cursor() as c:
    c.execute('SELECT current_database(), current_user, version()')
    print('IDENTITY:', c.fetchone())

    c.execute(\"SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename\")
    tables = [r[0] for r in c.fetchall()]
    print(f'EXISTING_TABLES ({len(tables)}):', tables)

    c.execute(\"\"\"
        SELECT rolname, rolsuper, rolbypassrls, rolcanlogin
        FROM pg_roles
        WHERE rolname IN ('hms_app', current_user)
        ORDER BY rolname
    \"\"\")
    print('ROLES:', c.fetchall())

    c.execute(\"\"\"
        SELECT
            pg_has_role(current_user, 'hms_app', 'MEMBER'),
            pg_has_role(current_user, 'hms_app', 'USAGE'),
            pg_has_role(current_user, 'hms_app', 'SET'),
            CASE
                WHEN EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'neon_superuser')
                THEN pg_has_role('hms_app', 'neon_superuser', 'MEMBER')
                ELSE false
            END
    \"\"\")
    print('HMS_APP_GRANTS (MEMBER, USAGE, SET, IS_NEON_SUPERUSER):', c.fetchone())

with transaction.atomic():
    with connection.cursor() as c:
        c.execute('SET LOCAL ROLE hms_app')
        c.execute('SELECT current_user')
        print('SET_LOCAL_ROLE_OK:', c.fetchone())
        c.execute('RESET ROLE')
"
```

Expected output before migrating:
- `IDENTITY`: `('neondb', 'neondb_owner', 'PostgreSQL 18.7 ...')`
- `EXISTING_TABLES (0)`: `[]` *(confirm database is empty)*
- `hms_app`: `rolsuper=False`, `rolbypassrls=False`
- `HMS_APP_GRANTS`: `(True, ..., True, False)` (`MEMBER=True`, `SET=True`, `IS_NEON_SUPERUSER=False`)
- `SET_LOCAL_ROLE_OK`: `('hms_app',)`

### 3B. Django Production System Check & Migration Plan
```bash
../.venv/bin/python manage.py check --deploy
../.venv/bin/python manage.py check
../.venv/bin/python manage.py migrate --plan
```

---

## 4. Explicit Approval Gate

**STOP here.** Review the output of Section 3 carefully:
- Confirm `IDENTITY` is `neondb` / `neondb_owner` on the Singapore direct endpoint.
- Confirm `EXISTING_TABLES` is `0` (empty database) or matches expected state.
- Confirm `hms_app` has `rolbypassrls=False` and `IS_NEON_SUPERUSER=False`.
- Confirm `SET_LOCAL_ROLE_OK` returned `('hms_app',)`.
- Confirm `migrate --plan` lists only the expected 46 migrations (no unexpected apps).

**Do NOT run `migrate` until you explicitly approve.**

---

## 5. Phase 6 — Apply Django Migrations (After Approval Only)

```bash
../.venv/bin/python manage.py migrate
```

What happens with `hms_app` during `accounting.0002_rls_composite_fks_and_ledger_triggers`:
- The migration runs `IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hms_app') THEN CREATE ROLE hms_app NOLOGIN; END IF;`.
- Because `hms_app` already exists, PostgreSQL **safely skips `CREATE ROLE`** and does not recreate or alter it.
- It then adds the composite foreign keys, creates the append-only triggers on `transactions`, grants least-privilege permissions to `hms_app`, and enables `ENABLE` + `FORCE ROW LEVEL SECURITY` with `*_hospital_isolation` policies on all 8 Accounting tables.

---

## 6. Post-Migration Verification (Read-Only)

Run immediately after `migrate` finishes:

```bash
# 1. Confirm all migrations show [X]
../.venv/bin/python manage.py showmigrations --list

# 2. Confirm zero ungenerated model changes
../.venv/bin/python manage.py makemigrations --check --dry-run

# 3. Django system check
../.venv/bin/python manage.py check

# 4. Run the strictly read-only production preflight SQL (verify all 8 RLS tables,
#    policies, append-only triggers, hms_app privileges, and PostgreSQL 18 checks)
PGPASSWORD="$POSTGRES_PASSWORD" psql \
  "host=$POSTGRES_HOST port=$POSTGRES_PORT dbname=$POSTGRES_DB user=$POSTGRES_USER sslmode=require" \
  -f ../docs/PRODUCTION_DATABASE_PREFLIGHT.sql
```

Expected preflight verification results:
- All 8 Accounting tables (`accounts`, `income_categories`, `expense_categories`, `invoices`, `invoice_items`, `payments`, `expenses`, `transactions`): `rls_enabled = t`, `force_rls_enabled = t`, and `*_hospital_isolation` policy present.
- `transactions`: both `trg_transactions_no_update_delete` and `trg_transactions_no_truncate` triggers present.
- `hms_app` grants:
  - 7 tables: `INSERT, SELECT, UPDATE`
  - `transactions`: **`INSERT, SELECT` ONLY** (no `UPDATE`, `DELETE`, or `TRUNCATE`).
- `hms_app_is_neon_superuser = f`, `can_set_role_hms_app = t`.

> **Reminder:** Do **NOT** create demo patients, doctors, users, hospitals, or invoices in production.

### Clean Up Shell Session Secrets When Done
```bash
unset POSTGRES_PASSWORD DJANGO_SECRET_KEY POSTGRES_HOST
```

---

## 7. Backup & Restore Procedure (Neon Direct Connection)

Always store backups **outside** this Git repository and verify before future migrations:

```bash
mkdir -p "$HOME/hms-backups"
BACKUP_FILE="$HOME/hms-backups/hms_neondb_$(date -u +%Y%m%d_%H%M%S).dump"

# Enter password securely (if not already set in session)
read -rs -p "Neon DB password: " PGPASSWORD && export PGPASSWORD && echo

pg_dump -h "$POSTGRES_HOST" -p 5432 -U neondb_owner -d neondb -Fc --no-owner --no-acl -f "$BACKUP_FILE"
unset PGPASSWORD

# Verify file exists and archive is readable
ls -lh "$BACKUP_FILE"
pg_restore --list "$BACKUP_FILE" | head -n 30
```

To verify restore safely:
1. Create a temporary branch/database in Neon Console.
2. Restore `$BACKUP_FILE` into the **temporary** database using `pg_restore --no-owner --no-acl -d "<temp-db>" "$BACKUP_FILE"`.
3. Run `docs/PRODUCTION_DATABASE_PREFLIGHT.sql` on the temporary branch.
4. Never apply future schema migrations if backup restore verification fails.

---

## 8. Common Errors & Solutions

| Error | Cause | Fix |
| --- | --- | --- |
| `permission denied to set role "hms_app"` | Connected user lacks `SET` privilege on `hms_app` | Verify `GRANT hms_app TO neondb_owner WITH SET TRUE;` using the Neon owner role. |
| `ImproperlyConfigured: DJANGO_MEDIA_STORAGE_BACKEND must be 's3'` | Cloudflare R2 not yet configured | For temporary migration commands only, `export DJANGO_ALLOW_EPHEMERAL_MEDIA=true`. Configure R2 before live user uploads. |
| `ImproperlyConfigured: DJANGO_CSRF_TRUSTED_ORIGINS ...` | Missing or non-HTTPS CSRF origin in production mode | Set `DJANGO_CSRF_TRUSTED_ORIGINS="https://<your-vercel-domain>"` (or temporary `https://placeholder.invalid` for migration CLI only). |
| `SSL connection is required` / handshake error | Missing `POSTGRES_SSLMODE=require` | Ensure `export POSTGRES_SSLMODE=require`. |
| Connection timeout / unreachable host | Neon compute waking up or wrong hostname | Retry once after a few seconds; confirm `POSTGRES_CONNECT_TIMEOUT=15` and exact Direct hostname (no `-pooler`). |
| `SET LOCAL ROLE` / advisory lock oddities | Using pooled `-pooler` endpoint | Switch `POSTGRES_HOST` to the Direct hostname immediately. |
| `role "hms_app" already exists` | Running manual `CREATE ROLE` again | Skip manual creation — `accounting.0002` safely uses `IF NOT EXISTS`. |
