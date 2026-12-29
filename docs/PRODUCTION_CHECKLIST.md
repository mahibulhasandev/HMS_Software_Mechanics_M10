# HMS Software Mechanics M10 — Production Deployment Checklist

Use this checklist together with [DEPLOYMENT_GUIDE.md](./DEPLOYMENT_GUIDE.md) and [PRODUCTION_DATABASE_PREFLIGHT.sql](./PRODUCTION_DATABASE_PREFLIGHT.sql).

---

## Pre-Deployment (Must ALL be checked before going live)

### 1. Repository & Build Verification
- [ ] On intended release branch/commit (no unintended uncommitted files or `.env` files tracked in Git).
- [ ] `backend/requirements.txt` contains pinned `gunicorn`, `whitenoise`, `django-storages`, and `boto3`.
- [ ] `backend/.python-version` is set to `3.13`.
- [ ] `cd backend && python manage.py check` passes with 0 issues.
- [ ] `cd backend && python manage.py test apps --verbosity 1` passes 100%.
- [ ] `cd backend && python manage.py collectstatic --noinput` succeeds with `DJANGO_ENV=production`.
- [ ] `cd frontend/admin-panel && npx tsc --noEmit && npm test && npm run build` passes.

### 2. Neon PostgreSQL Preparation
- [ ] Neon project created; **direct (non-pooler)** endpoint hostname recorded.
- [ ] Fresh custom-format backup (`pg_dump -Fc`) created outside the repository and verified with `pg_restore --list`.
- [ ] Backup restore tested on a separate temporary Neon branch / database.
- [ ] All pending migrations reviewed via `python manage.py migrate --plan` (including `clinic.0004`, `diagnostic.0005`, `pharmacy.0002`).
- [ ] Migrations applied to Neon **after** backup verification.
- [ ] `docs/PRODUCTION_DATABASE_PREFLIGHT.sql` executed and verified:
  - [ ] `hms_app` has `rolsuper = false` and `rolbypassrls = false`.
  - [ ] `pg_has_role(current_user, 'hms_app', 'MEMBER')` returns `true`.
  - [ ] All 8 Accounting tables show `rls_enabled = true` and `force_rls_enabled = true`.
  - [ ] All 8 `*_hospital_isolation` policies exist.
  - [ ] `trg_transactions_no_update_delete` and `trg_transactions_no_truncate` exist on `transactions`.
  - [ ] `hms_app` has `SELECT, INSERT` ONLY on `transactions` (no `UPDATE`/`DELETE`/`TRUNCATE`).

### 3. Persistent Media Storage (S3-Compatible)
- [ ] Private object storage bucket created (Cloudflare R2, AWS S3, Backblaze B2, etc.).
- [ ] Public bucket access disabled; signed URLs enabled (`DJANGO_S3_QUERYSTRING_AUTH=true`).
- [ ] Access key scoped strictly to that bucket (least privilege).
- [ ] `DJANGO_MEDIA_STORAGE_BACKEND=s3` and `DJANGO_S3_*` credentials added to Koyeb secrets.

### 4. Koyeb Backend Setup
- [ ] Working/root directory set to `backend`.
- [ ] Build command installs `requirements.txt` and runs `python manage.py collectstatic --noinput`.
- [ ] Start command: `gunicorn hms.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers ${WEB_CONCURRENCY:-2} --timeout 60`.
- [ ] All required `DJANGO_*` and `POSTGRES_*` environment variables configured as Koyeb secrets/env vars.
- [ ] `DJANGO_SECRET_KEY` is freshly generated (>= 50 random characters, never `django-insecure-`).
- [ ] `DJANGO_DEBUG=false`, `DJANGO_ENV=production`, `DJANGO_BEHIND_TLS_PROXY=true`.
- [ ] `DJANGO_SESSION_COOKIE_SECURE=true`, `DJANGO_CSRF_COOKIE_SECURE=true`.
- [ ] Health check configured to `GET /api/health/ready/` (HTTP `200`).

### 5. Vercel Frontend Setup
- [ ] `REPLACE_WITH_KOYEB_BACKEND_HOST` in `frontend/admin-panel/vercel.json` replaced with the real Koyeb service hostname.
- [ ] Root Directory: `frontend/admin-panel`, Framework: `Vite`, Install: `npm ci`, Build: `npm run build`, Output: `dist`.
- [ ] `VITE_API_BASE_URL` is **unset** (blank).
- [ ] Zero Django secrets or database credentials present in Vercel environment variables.
- [ ] Final HTTPS Vercel URL added to Koyeb `DJANGO_CSRF_TRUSTED_ORIGINS` (and `DJANGO_ALLOWED_HOSTS` if proxy forwards original `Host`).

---

## Post-Deployment Verification (Live)
- [ ] `GET https://<koyeb-host>/api/health/live/` → `200` `{"status": "ok"}`.
- [ ] `GET https://<koyeb-host>/api/health/ready/` → `200` `{"status": "ok", "database": "ok"}`.
- [ ] `GET https://<vercel-domain>/api/auth/csrf/` → `200` and sets `Secure` `csrftoken` cookie on Vercel origin.
- [ ] `POST https://<vercel-domain>/api/auth/login/` → `200` with `HttpOnly; Secure; SameSite=Lax` `sessionid` cookie.
- [ ] `GET https://<vercel-domain>/api/auth/me/` returns expected user & active hospital employments.
- [ ] Deep SPA route reload (e.g., `/hospital/doctors`, `/clinic`, `/pharmacy`, `/diagnostic`, `/accounting`) returns `200` SPA (not `404`).
- [ ] Cross-hospital access and suspended-hospital login remain denied (`403`).
- [ ] Authenticated `POST`/`PATCH` calls pass CSRF protection cleanly.
- [ ] Uploading a test doctor profile picture stores the object in S3-compatible bucket and serves via signed URL.
- [ ] Django `/admin/` static assets load properly via WhiteNoise.
- [ ] No sensitive errors or tracebacks appear in browser responses or Koyeb public responses.
