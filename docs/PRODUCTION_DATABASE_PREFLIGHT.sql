-- HMS Software Mechanics M10 — Production Database Read-Only Preflight Audit
-- Purpose: Verify Neon/PostgreSQL RLS role, policies, triggers, and least-privilege grants.
-- Safety: STRICTLY READ-ONLY. Contains zero DDL, DML, or role modifications.

-- 1. Identify connected database, server version, and active role
SELECT
    current_database() AS database_name,
    current_user AS connected_role,
    session_user AS session_role,
    version() AS postgres_version;

-- 2. Verify hms_app role attributes (MUST be non-superuser and BYPASSRLS=false)
SELECT
    rolname,
    rolsuper,
    rolbypassrls,
    rolcanlogin,
    rolcreaterole,
    rolcreatedb
FROM pg_roles
WHERE rolname IN ('hms_app', current_user)
ORDER BY rolname;

-- 3. Verify connected user has membership to execute SET LOCAL ROLE hms_app
SELECT
    current_user AS connected_role,
    pg_has_role(current_user, 'hms_app', 'MEMBER') AS is_member_of_hms_app,
    pg_has_role(current_user, 'hms_app', 'USAGE') AS has_usage_of_hms_app;

-- 4. Verify RLS and FORCE ROW LEVEL SECURITY are enabled on all 8 Accounting tables
SELECT
    t.tablename,
    t.rowsecurity AS rls_enabled,
    c.relforcerowsecurity AS force_rls_enabled
FROM pg_tables t
JOIN pg_class c
    ON c.relname = t.tablename
JOIN pg_namespace n
    ON n.oid = c.relnamespace
   AND n.nspname = t.schemaname
WHERE t.schemaname = 'public'
  AND t.tablename IN (
      'accounts',
      'income_categories',
      'expense_categories',
      'invoices',
      'invoice_items',
      'payments',
      'expenses',
      'transactions'
  )
ORDER BY t.tablename;

-- 5. Verify tenant-isolation policies exist on all 8 Accounting tables
SELECT
    tablename,
    policyname,
    permissive,
    roles,
    cmd,
    qual,
    with_check
FROM pg_policies
WHERE schemaname = 'public'
  AND tablename IN (
      'accounts',
      'income_categories',
      'expense_categories',
      'invoices',
      'invoice_items',
      'payments',
      'expenses',
      'transactions'
  )
ORDER BY tablename, policyname;

-- 6. Verify append-only ledger triggers on transactions table
SELECT
    event_object_table AS table_name,
    trigger_name,
    event_manipulation,
    action_timing,
    action_statement
FROM information_schema.triggers
WHERE trigger_schema = 'public'
  AND event_object_table = 'transactions'
ORDER BY trigger_name, event_manipulation;

-- 7. Verify least-privilege table grants for hms_app
-- Expected:
--   - accounts, income_categories, expense_categories, invoices, invoice_items, payments, expenses: SELECT, INSERT, UPDATE
--   - transactions: SELECT, INSERT ONLY (NO UPDATE, NO DELETE, NO TRUNCATE)
SELECT
    table_name,
    string_agg(privilege_type, ', ' ORDER BY privilege_type) AS privileges
FROM information_schema.role_table_grants
WHERE table_schema = 'public'
  AND grantee = 'hms_app'
  AND table_name IN (
      'accounts',
      'income_categories',
      'expense_categories',
      'invoices',
      'invoice_items',
      'payments',
      'expenses',
      'transactions'
  )
GROUP BY table_name
ORDER BY table_name;

-- 8. Check applied django_migrations for the 3 apps with pending P0 migrations
SELECT app, name, applied
FROM django_migrations
WHERE app IN ('clinic', 'diagnostic', 'pharmacy', 'accounting')
ORDER BY app, name;
