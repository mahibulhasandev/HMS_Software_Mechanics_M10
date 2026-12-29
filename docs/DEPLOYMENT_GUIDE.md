# HMS Software Mechanics M10 — Production Deployment Guide

Complete deployment and operations handover for **HMS Software Mechanics M10** using:

- **Frontend:** Vercel (`frontend/admin-panel/`) — React 18 + TypeScript + Vite with Same-Origin Rewrite Proxy
- **Backend:** Koyeb (`backend/`) — Django 6.1.2 + DRF 3.18.3 + Gunicorn + WhiteNoise
- **Database:** Neon PostgreSQL (direct, non-pooler connection)
- **Media Storage:** Provider-neutral S3-compatible private bucket (`django-storages` + `boto3`)

Companion documents:
- [PRODUCTION_CHECKLIST.md](./PRODUCTION_CHECKLIST.md) — GO/NO-GO pre-deploy & post-deploy checklist
- [PRODUCTION_DATABASE_PREFLIGHT.sql](./PRODUCTION_DATABASE_PREFLIGHT.sql) — Strictly read-only RLS, role, trigger, and grant verification script

> **Security Rule:** Never commit real passwords, secret keys, bucket keys, or database backups into Git or write them into documentation.

---

## 1. Project Architecture

```text
Browser
  │  HTTPS (same origin: https://<your-vercel-domain>)
  ▼
Vercel (React + Vite SPA)
  ├─ /api/:path*  ──external rewrite──▶  https://<your-koyeb-backend-host>/api/:path*
  └─ non-/api/*   ──SPA fallback──────▶  /index.html
                                               │
                                               ▼
                                    Koyeb (Gunicorn + Django + WhiteNoise)
                                      ├─ Static (/static/)  ──▶ WhiteNoise (admin assets)
                                      ├─ Media (uploads)    ──▶ S3-compatible private bucket
                                      └─ DB queries (TLS)   ──▶ Neon PostgreSQL (direct host)
                                                                  └─ Accounting RLS: SET LOCAL ROLE hms_app
```

**Why Same-Origin Rewrite Proxy?**
- All four frontend API clients (`apiClient.ts`, `authService.ts`, `hospitalService.ts`, `staffService.ts`) call `${VITE_API_BASE_URL ?? ''}/api/...` with `credentials: 'include'`.
- `authService.ts` reads `csrftoken` from `document.cookie` and sends `X-CSRFToken` on unsafe methods (`POST`/`PUT`/`PATCH`/`DELETE`).
- Proxying `/api/:path*` through Vercel keeps session and CSRF cookies same-origin with the browser, avoiding CORS middleware and cross-domain cookie blocking while keeping `HttpOnly` on `sessionid`, `Secure=True`, and `SameSite=Lax`.

---

## 2. Local Setup

### Backend
```bash
cd backend
cp .env.example .env
# Edit .env with your local PostgreSQL settings (never commit .env)
../.venv/bin/pip install -r requirements.txt
../.venv/bin/python manage.py check
../.venv/bin/python manage.py runserver 127.0.0.1:8000
```

### Frontend
```bash
cd frontend/admin-panel
npm ci
npm run dev
```
Local `vite.config.ts` proxies `/api` → `http://127.0.0.1:8000` automatically.

---

## 3. Vercel Configuration (`frontend/admin-panel`)

### Project Settings

| Setting | Exact Value |
| --- | --- |
| **Root Directory** | `frontend/admin-panel` |
| **Framework Preset** | `Vite` |
| **Install Command** | `npm ci` |
| **Build Command** | `npm run build` *(runs `tsc && vite build`)* |
| **Output Directory** | `dist` |

### `frontend/admin-panel/vercel.json`

```json
{
  "rewrites": [
    {
      "source": "/api/:path*",
      "destination": "https://REPLACE_WITH_KOYEB_BACKEND_HOST/api/:path*"
    },
    {
      "source": "/((?!api(?:/|$)).*)",
      "destination": "/index.html"
    }
  ]
}
```

Key rules:
- `/api/:path*` is **first**, and the SPA fallback negative lookahead explicitly excludes `/api` and `/api/...`.
- Do **not** add `"trailingSlash": false` (DRF endpoints require trailing slashes).
- Replace `REPLACE_WITH_KOYEB_BACKEND_HOST` with your real Koyeb hostname (no `https://` prefix duplication, no trailing slash) before deploying. Static `vercel.json` rewrites do **not** read runtime env vars.
- Leave `VITE_API_BASE_URL` **unset** (empty) in Vercel. Do **not** place Django or database secrets in Vercel.

### Production vs. Preview Domain CSRF Behavior
- **Production domain** (`https://<your-vercel-domain>`): Add this exact HTTPS origin to Koyeb's `DJANGO_CSRF_TRUSTED_ORIGINS`. Because the browser talks only to Vercel, cookies stay scoped to that exact domain.
- **Preview domains** (`https://<git-branch>-<project>.vercel.app`): Each preview URL is a distinct origin. Django rejects wildcards in `DJANGO_CSRF_TRUSTED_ORIGINS` when `DJANGO_ENV=production`. Therefore:
  - Read-only `GET` requests work through the rewrite, **but** `POST`/`PATCH`/`DELETE` calls (including login) will fail CSRF (`403`) on preview URLs unless that exact preview HTTPS origin is temporarily added to `DJANGO_CSRF_TRUSTED_ORIGINS`.
  - Never disable CSRF or allow wildcard origins to accommodate previews.

---

## 4. Koyeb Backend Configuration (`backend`)

| Setting | Exact Value |
| --- | --- |
| **Repository Type** | Monorepo |
| **Work / Root Directory** | `backend` |
| **Python Version** | `3.13` *(pinned via `backend/.python-version`)* |
| **Build Command** | `pip install -r requirements.txt && DJANGO_DEBUG=false python manage.py collectstatic --noinput` |
| **Start Command** | `gunicorn hms.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers ${WEB_CONCURRENCY:-2} --timeout 60` |
| **Port** | `$PORT` (auto-provided by Koyeb, commonly `8000`) |
| **Health Check Path** | `/api/health/ready/` (HTTP `200`) |

> **Important Build Note:** Passing `DJANGO_DEBUG=false` during build-time `collectstatic` enables `CompressedManifestStaticFilesStorage` without requiring runtime DB/S3 secrets at build time. The live server itself **must** run with `DJANGO_ENV=production` and `DJANGO_DEBUG=false`.

---

## 5. Neon PostgreSQL Configuration (Direct vs. Pooled Analysis)

### Why Direct Connection Is Recommended
Inspection of `backend/apps/accounting/rls.py` shows:
- `accounting_rls_context(hospital_id)` enforces `if not connection.in_atomic_block: raise ValidationError(...)`.
- Inside `transaction.atomic()`, it executes:
  ```sql
  SET LOCAL ROLE hms_app;
  SELECT set_config('app.hospital_id', %s, true);
  ```
- In its `finally:` block, it executes:
  ```sql
  SELECT set_config('app.hospital_id', '', true);
  RESET ROLE;
  ```
- While `SET LOCAL ROLE` and `set_config(..., is_local=true)` are transaction-scoped, **PostgreSQL `RESET ROLE` resets to the session role**, and **PgBouncer transaction pooling (`-pooler`)** shares server connections across clients. Combined with Django's `CONN_MAX_AGE=0` (defaulted in `settings.py`), Neon's **direct (non-pooler)** endpoint guarantees deterministic session isolation, supports `pg_dump`/`pg_restore`, supports Django schema migrations, and avoids PgBouncer edge cases with `RESET ROLE` and advisory locks (`pg_advisory_xact_lock` used in appointment booking).
- **Always** use Neon's **direct (non-pooler) hostname** for:
  - `pg_dump` / `pg_restore` backups
  - `python manage.py migrate`
  - Application runtime (recommended for HMS M10). If you ever evaluate Neon's `-pooler` host later, keep `POSTGRES_CONN_MAX_AGE=0` and re-run full RLS, advisory-lock, and concurrency tests against a pooled Neon branch first.

### Connection Settings
- `POSTGRES_SSLMODE=require` (also auto-defaulted in production for non-localhost hosts)
- `POSTGRES_CONN_MAX_AGE=0` (safe default for Neon + transaction-local RLS)
- `POSTGRES_CONNECT_TIMEOUT=10` (default in production)
- `CONN_HEALTH_CHECKS=True` (enabled in `settings.py`)

---

## 6. Complete Environment Variable Reference

### A. Local Development (`backend/.env` — never commit)

| Variable | Required | Format / Example | Notes |
| --- | --- | --- | --- |
| `DJANGO_ENV` | Optional | `development` | Default `development` |
| `DJANGO_DEBUG` | Optional | `true` | Default `true` in dev |
| `DJANGO_SECRET_KEY` | Optional | `dev-only-...` | Fallback exists in dev only |
| `DJANGO_ALLOWED_HOSTS` | Optional | `localhost,127.0.0.1` | Comma-separated |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Optional | `http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173` | Dev defaults |
| `DJANGO_SESSION_COOKIE_SECURE` | Optional | `false` | HTTP localhost |
| `DJANGO_CSRF_COOKIE_SECURE` | Optional | `false` | HTTP localhost |
| `DJANGO_SESSION_COOKIE_SAMESITE` | Optional | `Lax` | `Lax`/`Strict`/`None` |
| `DJANGO_CSRF_COOKIE_SAMESITE` | Optional | `Lax` | `Lax`/`Strict`/`None` |
| `DJANGO_BEHIND_TLS_PROXY` | Optional | `false` | Local direct HTTP |
| `DJANGO_SECURE_SSL_REDIRECT` | Optional | `false` | Local direct HTTP |
| `DJANGO_SECURE_HSTS_SECONDS` | Optional | `0` | Disabled in dev |
| `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS` | Optional | `false` | Disabled in dev |
| `DJANGO_SECURE_HSTS_PRELOAD` | Optional | `false` | Disabled in dev |
| `DJANGO_SECURE_REFERRER_POLICY` | Optional | `same-origin` | Security header |
| `POSTGRES_DB` | Optional | `mydatabase` | Local Docker DB |
| `POSTGRES_USER` | Optional | `admin` | Local Docker user |
| `POSTGRES_PASSWORD` | Optional | `<local-dev-password>` | Local only |
| `POSTGRES_HOST` | Optional | `localhost` | Local DB host |
| `POSTGRES_PORT` | Optional | `5432` | Standard port |
| `POSTGRES_SSLMODE` | Optional | *(blank)* | No TLS locally |
| `POSTGRES_CONN_MAX_AGE` | Optional | `0` | Seconds |
| `POSTGRES_CONNECT_TIMEOUT` | Optional | *(blank)* | Client default |
| `DJANGO_STATIC_URL` | Optional | `/static/` | Static URL prefix |
| `DJANGO_STATIC_ROOT` | Optional | `staticfiles` | Target dir |
| `DJANGO_LOG_LEVEL` | Optional | `INFO` | Console logger level |
| `DJANGO_MEDIA_URL` | Optional | `/media/` | Media URL prefix |
| `DJANGO_MEDIA_ROOT` | Optional | `media` | Local media dir |
| `DJANGO_MEDIA_STORAGE_BACKEND` | Optional | `local` | `local` or `s3` |
| `DJANGO_ALLOW_EPHEMERAL_MEDIA` | Optional | `false` | Ignored outside prod |

### B. Koyeb Production (Configure in Koyeb Dashboard / Secrets)

| Variable | Required | Format / Placeholder | Notes |
| --- | --- | --- | --- |
| `DJANGO_ENV` | **Required** | `production` | Enables strict fail-closed checks |
| `DJANGO_DEBUG` | **Required** | `false` | `ImproperlyConfigured` if `true` |
| `DJANGO_SECRET_KEY` | **Required (Secret)** | `<random-50+-chars>` | Must not start with `django-insecure-` |
| `DJANGO_ALLOWED_HOSTS` | **Required** | `<koyeb-host>` | Comma-separated, no wildcard `*` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | **Required** | `https://<vercel-domain>` | Explicit `https://` origins only, no `*` |
| `DJANGO_BEHIND_TLS_PROXY` | **Required** | `true` | Trusts `X-Forwarded-Proto: https` |
| `DJANGO_SESSION_COOKIE_SECURE` | **Required** | `true` | Enforced in production |
| `DJANGO_CSRF_COOKIE_SECURE` | **Required** | `true` | Enforced in production |
| `DJANGO_SESSION_COOKIE_SAMESITE` | Optional | `Lax` | Default `Lax` |
| `DJANGO_CSRF_COOKIE_SAMESITE` | Optional | `Lax` | Default `Lax` |
| `DJANGO_SECURE_SSL_REDIRECT` | Optional | `true` | Default `true` in prod |
| `DJANGO_SECURE_HSTS_SECONDS` | Optional | `31536000` | Start lower (e.g. `300`) until HTTPS verified, then raise |
| `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS` | Optional | `true` | Default `true` in prod |
| `DJANGO_SECURE_HSTS_PRELOAD` | Optional | `false` | Enable only when ready for preload |
| `DJANGO_SECURE_REFERRER_POLICY` | Optional | `same-origin` | Default `same-origin` |
| `POSTGRES_DB` | **Required** | `<neon-db-name>` | Neon database |
| `POSTGRES_USER` | **Required** | `<neon-db-user>` | Must be able to `SET LOCAL ROLE hms_app` |
| `POSTGRES_PASSWORD` | **Required (Secret)** | `<neon-db-password>` | Store as Koyeb Secret |
| `POSTGRES_HOST` | **Required** | `<neon-direct-host>` | Direct (non-pooler) hostname |
| `POSTGRES_PORT` | Optional | `5432` | Default `5432` |
| `POSTGRES_SSLMODE` | Optional | `require` | Auto-defaults to `require` in prod |
| `POSTGRES_CONN_MAX_AGE` | Optional | `0` | Default `0` |
| `POSTGRES_CONNECT_TIMEOUT` | Optional | `10` | Default `10` in prod |
| `DJANGO_LOG_LEVEL` | Optional | `INFO` | Structured stdout logging |
| `DJANGO_STATIC_URL` | Optional | `/static/` | WhiteNoise prefix |
| `DJANGO_STATIC_ROOT` | Optional | `staticfiles` | Collected output dir |
| `DJANGO_MEDIA_STORAGE_BACKEND` | **Required** | `s3` | Prod rejects `local` unless overridden |
| `DJANGO_ALLOW_EPHEMERAL_MEDIA` | Optional | `false` | Set `true` ONLY for temporary non-upload testing |
| `DJANGO_S3_BUCKET_NAME` | **Required (if `s3`)** | `<bucket-name>` | Private bucket |
| `DJANGO_S3_ACCESS_KEY_ID` | **Required (Secret, if `s3`)** | `<access-key-id>` | Scoped bucket key |
| `DJANGO_S3_SECRET_ACCESS_KEY` | **Required (Secret, if `s3`)** | `<secret-access-key>` | Store as Koyeb Secret |
| `DJANGO_S3_REGION_NAME` | Optional | `<region-or-auto>` | e.g. `us-east-1` or `auto` for R2 |
| `DJANGO_S3_ENDPOINT_URL` | Optional | `https://<account>.r2.cloudflarestorage.com` | Required for R2/B2/MinIO; blank for AWS S3 |
| `DJANGO_S3_CUSTOM_DOMAIN` | Optional | *(blank)* | Leave blank for private signed URLs |
| `DJANGO_S3_LOCATION` | Optional | `media` | Key prefix inside bucket |
| `DJANGO_S3_QUERYSTRING_AUTH` | Optional | `true` | Keep `true` for private signed URLs |
| `DJANGO_S3_URL_EXPIRE_SECONDS` | Optional | `300` | Signed URL TTL (5 minutes) |
| `DJANGO_EMAIL_BACKEND` | Optional | `django.core.mail.backends.smtp.EmailBackend` | Default in prod |
| `EMAIL_HOST` / `EMAIL_PORT` / `EMAIL_USE_TLS` | Optional | `<smtp-host>` / `587` / `true` | Required for password reset emails |
| `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` | Optional (Secret) | `<smtp-credentials>` | Required for SMTP |
| `DEFAULT_FROM_EMAIL` | Optional | `noreply@<your-domain>` | Sender address |
| `PORT` | Runtime | `8000` | Provided automatically by Koyeb |
| `WEB_CONCURRENCY` | Optional | `2` | Gunicorn worker count |

### C. Vercel Production

| Variable | Value |
| --- | --- |
| `VITE_API_BASE_URL` | **Unset / empty** (uses same-origin rewrite proxy) |

Do **not** set any `DJANGO_*`, `POSTGRES_*`, or `DJANGO_S3_*` variables in Vercel.

---

## 7. Gunicorn Start Command

```bash
gunicorn hms.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers ${WEB_CONCURRENCY:-2} --timeout 60
```
- Entry point: `hms.wsgi:application` (run from `backend/`).
- Binds to `0.0.0.0` and reads Koyeb's `$PORT` environment variable.
- `WEB_CONCURRENCY` defaults to `2` workers (adjust based on Koyeb instance RAM).

---

## 8. Static Files & WhiteNoise

- `whitenoise.middleware.WhiteNoiseMiddleware` is positioned immediately after `SecurityMiddleware`.
- In production (`DJANGO_ENV=production` or `DJANGO_DEBUG=false`), Django uses `whitenoise.storage.CompressedManifestStaticFilesStorage` for hashed, compressed caching of Django Admin & DRF static assets.
- In development (`DJANGO_DEBUG=true`), Django uses standard `StaticFilesStorage`.
- Manual verification command:
  ```bash
  cd backend
  DJANGO_DEBUG=false python manage.py collectstatic --noinput
  ```

---

## 9. Persistent Media Storage (S3-Compatible)

Audit finding:
- Model upload field: `Doctor.profile_picture` (`ImageField(upload_to='doctors/profiles/', null=True, blank=True)`).
- Diagnostic `file_url` and `external_prescription_file_url` store URL strings (no local file upload).
- No sensitive medical PDF `FileField` currently writes to container disk, and `settings.py` enforces **private signed URLs by default** (`default_acl: None`, `querystring_auth: True`, 300s expiry) so any future uploaded files are never exposed publicly.
- If `DJANGO_ENV=production` and `DJANGO_MEDIA_STORAGE_BACKEND=local`, Django **fails closed** with `ImproperlyConfigured` unless `DJANGO_ALLOW_EPHEMERAL_MEDIA=true` is explicitly set.

**Required external setup for persistent uploads:**
1. Create a **private** S3-compatible bucket (AWS S3, Cloudflare R2, or Backblaze B2).
2. Create an API key/access key restricted strictly to read/write objects in that single bucket.
3. Configure `DJANGO_MEDIA_STORAGE_BACKEND=s3`, `DJANGO_S3_BUCKET_NAME`, `DJANGO_S3_ACCESS_KEY_ID`, `DJANGO_S3_SECRET_ACCESS_KEY`, and (if non-AWS) `DJANGO_S3_ENDPOINT_URL` / `DJANGO_S3_REGION_NAME`.

---

## 10. Health Check Endpoints

Two unauthenticated, read-only (`GET`/`HEAD` only, `Cache-Control: no-store`) endpoints are registered in `backend/hms/urls.py`:

| Endpoint | Checks | Success Response | Failure Response |
| --- | --- | --- | --- |
| `GET /api/health/live/` | Application process alive (does **not** query DB) | `200` `{"status": "ok"}` | — |
| `GET /api/health/ready/` | Process + DB connectivity (`SELECT 1`) | `200` `{"status": "ok", "database": "ok"}` | `503` `{"status": "unavailable", "database": "unavailable"}` |

**Which endpoint should Koyeb use?**
- Use **`/api/health/ready/`** for Koyeb HTTP readiness/deployment health checks so Koyeb does not route traffic to a container whose database connection or credentials are broken.
- Use `/api/health/live/` for process-only liveness monitoring so a brief Neon wake-up/outage does not trigger unnecessary container restart loops if you configure separate liveness vs. readiness probes.
- Neither endpoint exposes SQL errors, hostnames, credentials, or stack traces.

---

## 11. RLS Role Verification (Neon)

Run the strictly read-only script [PRODUCTION_DATABASE_PREFLIGHT.sql](./PRODUCTION_DATABASE_PREFLIGHT.sql) against your Neon **direct** connection via `psql`:

```bash
psql "host=<neon-direct-host> port=5432 dbname=<neon-db-name> user=<neon-db-user> sslmode=require" \
  -f docs/PRODUCTION_DATABASE_PREFLIGHT.sql
```

Expected results:
1. `hms_app`: `rolsuper = false`, `rolbypassrls = false`.
2. `is_member_of_hms_app = true` (connected user can execute `SET LOCAL ROLE hms_app`).
3. All 8 Accounting tables show `rls_enabled = true` and `force_rls_enabled = true`.
4. All 8 `*_hospital_isolation` policies exist.
5. `transactions` has both `trg_transactions_no_update_delete` and `trg_transactions_no_truncate`.
6. `hms_app` grants: `SELECT, INSERT, UPDATE` on 7 tables; **`SELECT, INSERT` ONLY** on `transactions`.

If `is_member_of_hms_app` is `false`, grant membership manually as the Neon database owner role (do **not** grant `SUPERUSER` or `BYPASSRLS` to `hms_app`):
```sql
GRANT hms_app TO "<neon-db-user>";
```

---

## 12. Database Backup & Restore Procedure (Neon)

> **Mandatory Rule:** Never apply production migrations without a fresh, verified backup stored **outside** this Git repository.

### Create Backup (No Password in Shell History or Repo)
Use `read -s` (bash) so the password never appears in command arguments or shell history:

```bash
mkdir -p "$HOME/hms-backups"
export PGHOST="<neon-direct-host>"
export PGPORT="5432"
export PGDATABASE="<neon-db-name>"
export PGUSER="<neon-db-user>"
export PGSSLMODE="require"
read -rs -p "Neon DB Password: " PGPASSWORD && export PGPASSWORD && echo

BACKUP_FILE="$HOME/hms-backups/hms_neon_$(date -u +%Y%m%d_%H%M%S).dump"
pg_dump -Fc --no-owner --no-acl -f "$BACKUP_FILE"
unset PGPASSWORD
```

### Verify Backup File & Archive Integrity
```bash
ls -lh "$BACKUP_FILE"
pg_restore --list "$BACKUP_FILE" | head -n 30
```

### Verify Restore on a Temporary Neon Branch / Database
1. In the Neon Console, create a temporary branch/database (e.g. `restore-verify-temp`).
2. Restore into the temporary database (**never** into production):
   ```bash
   export PGHOST="<temp-branch-direct-host>"
   export PGDATABASE="<temp-db-name>"
   export PGUSER="<temp-db-user>"
   export PGSSLMODE="require"
   read -rs -p "Temp DB Password: " PGPASSWORD && export PGPASSWORD && echo
   pg_restore --no-owner --no-acl -d "$PGDATABASE" "$BACKUP_FILE"
   unset PGPASSWORD
   ```
3. Verify row counts and run `docs/PRODUCTION_DATABASE_PREFLIGHT.sql` on the temporary branch.
4. **If restore verification fails, STOP — do NOT apply migrations.**

---

## 13. Pending Migration Plan (Phase P0)

All 3 pending migrations are strictly additive `AlterField` changes switching ORM `on_delete` from `CASCADE` → `PROTECT` (zero destructive SQL, zero table rewrites, zero data migrations):

1. `clinic.0004_alter_diagnosis_consultation_and_more` *(depends on `clinic.0003`)*
   - `diagnosis.consultation`: `CASCADE` → `PROTECT`
   - `prescriptionitem.prescription`: `CASCADE` → `PROTECT`
2. `diagnostic.0005_alter_diagnosticreport_test_order_and_more` *(depends on `diagnostic.0004`)*
   - `diagnosticreport.test_order`: `CASCADE` → `PROTECT`
   - `reportaccesstoken.report`: `CASCADE` → `PROTECT`
   - `testorderitem.test_order`: `CASCADE` → `PROTECT`
   - `testresult.test_order_item`: `CASCADE` → `PROTECT`
3. `pharmacy.0002_alter_medicinesaleitem_sale_and_more` *(depends on `pharmacy.0001`)*
   - `medicinesaleitem.sale`: `CASCADE` → `PROTECT`
   - `purchaseitem.purchase`: `CASCADE` → `PROTECT`

`python manage.py sqlmigrate` emits `-- (no-op)` SQL for all 8 fields on PostgreSQL (Django enforces `PROTECT` at the ORM layer; PostgreSQL FK constraints remain intact).

---

## 14. Migration Execution Instructions (Manual, Approved Window Only)

```bash
cd backend
export DJANGO_ENV=production
export DJANGO_DEBUG=false
# Load POSTGRES_* (direct Neon host, sslmode=require) and DJANGO_* secrets from secure env
python manage.py showmigrations --list
python manage.py migrate --plan
python manage.py migrate
python manage.py showmigrations --list
```

Verify all apps show `[X]`, then re-run `docs/PRODUCTION_DATABASE_PREFLIGHT.sql`.

---

## 15. Rollback Procedure

1. **Application Rollback (Koyeb / Vercel):**
   - Koyeb: Redeploy the previous healthy deployment revision in the Koyeb dashboard.
   - Vercel: Promote the previous healthy production deployment in Vercel Deployments.
2. **Database Rollback:**
   - The 3 P0 `AlterField` migrations are PostgreSQL `-- (no-op)` changes and can be reversed cleanly via `migrate clinic 0003`, `migrate diagnostic 0004`, `migrate pharmacy 0001` if ever required (not normally needed).
   - For any catastrophic data issue, restore the verified `.dump` file from Section 12 into a fresh Neon branch first, validate integrity, and swap connections during a maintenance window.

---

## 16. First Deployment Order

1. Prepare **Neon** (direct host, backup/branch, apply migrations in approved window, verify `PRODUCTION_DATABASE_PREFLIGHT.sql`).
2. Prepare **S3-compatible private bucket** and scoped access credentials.
3. Deploy **Koyeb backend** from `backend/` with all Section 6B env vars and `/api/health/ready/` health check.
4. Record the real Koyeb hostname (e.g. `your-service.koyeb.app`) and replace `REPLACE_WITH_KOYEB_BACKEND_HOST` in `frontend/admin-panel/vercel.json`.
5. Deploy **Vercel frontend** (`frontend/admin-panel`, Vite, `npm run build`, `dist`, `VITE_API_BASE_URL` unset).
6. Confirm the final `https://<vercel-domain>` is listed in Koyeb's `DJANGO_CSRF_TRUSTED_ORIGINS` (and `DJANGO_ALLOWED_HOSTS` if Vercel forwards the original `Host` header).
7. Execute Section 17 post-deployment verification.

---

## 17. Post-Deployment Verification

- `GET https://<koyeb-host>/api/health/live/` → `200` `{"status": "ok"}`
- `GET https://<koyeb-host>/api/health/ready/` → `200` `{"status": "ok", "database": "ok"}`
- `GET https://<vercel-domain>/api/auth/csrf/` → `200` + `Secure` `csrftoken` cookie on Vercel origin
- `POST https://<vercel-domain>/api/auth/login/` → `200` + `HttpOnly; Secure; SameSite=Lax` `sessionid` cookie
- `GET https://<vercel-domain>/api/auth/me/` → returns authenticated user & active employments
- Hospital-scoped `GET`/`POST`/`PATCH` actions succeed with `X-Hospital-ID` and `X-CSRFToken`
- Deep route reload (`/hospital/doctors`, `/clinic`, `/pharmacy`, `/diagnostic`, `/accounting`) returns `200` SPA (not `404`)
- Suspended hospital staff receive `403` and `"Hospital Access Suspended"` UI message
- Upload a test doctor profile picture and verify it persists in the S3-compatible bucket across restarts

---

## 18. Troubleshooting

| Symptom | Likely Cause & Fix |
| --- | --- |
| `400 Bad Request` (`DisallowedHost`) | Add the forwarded hostname to `DJANGO_ALLOWED_HOSTS` (check whether Vercel rewrites or forwards `Host`). |
| `403 CSRF verification failed` | Confirm `DJANGO_CSRF_TRUSTED_ORIGINS` includes the exact `https://<vercel-domain>` (no trailing slash) and `DJANGO_BEHIND_TLS_PROXY=true`. |
| Login succeeds (`200`) but `/api/auth/me/` returns `401/403` | Verify `VITE_API_BASE_URL` is unset (same-origin proxy active) and HTTPS is enabled (`SESSION_COOKIE_SECURE=true`). |
| Infinite `301` redirect loop | Set `DJANGO_BEHIND_TLS_PROXY=true` so Django recognizes `X-Forwarded-Proto: https`. |
| `503` on `/api/health/ready/` | Check Neon DB status, direct host, credentials, firewall, and `POSTGRES_SSLMODE=require` in Koyeb logs. |
| Accounting `permission denied for relation` / RLS failure | Run `PRODUCTION_DATABASE_PREFLIGHT.sql`; verify `hms_app` grants and `GRANT hms_app TO "<neon-db-user>";`. |
| `ImproperlyConfigured` on Koyeb boot | Missing required prod var (`DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `POSTGRES_*`, or `DJANGO_S3_*` when `DJANGO_MEDIA_STORAGE_BACKEND=s3`). |
| Django `/admin/` unstyled | Ensure `collectstatic --noinput` ran during Koyeb build and `WhiteNoiseMiddleware` is enabled. |

---

## 19. Secret Management

- Generate `DJANGO_SECRET_KEY` locally using:
  ```bash
  python -c "import secrets; print(secrets.token_urlsafe(64))"
  ```
- Store `DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD`, `DJANGO_S3_SECRET_ACCESS_KEY`, and `EMAIL_HOST_PASSWORD` strictly as encrypted secrets in Koyeb.
- Never place secrets in Git, `vercel.json`, `docs/`, or `VITE_*` variables (all `VITE_*` variables are bundled into public browser JS).
- Rotate credentials immediately if accidentally exposed.

---

## 20. Future Redeployment Procedure

1. Run local tests (`manage.py test apps`, `tsc --noEmit`, `npm test`, `npm run build`).
2. Review any new migrations with `migrate --plan` and `sqlmigrate`.
3. Take and verify a fresh Neon backup before any schema migration.
4. Push reviewed commits to the deployment branch.
5. Apply approved migrations against Neon direct host before/during Koyeb rollout.
6. Verify Koyeb `/api/health/ready/` returns `200`, then verify Vercel frontend login/CSRF/API flows.
