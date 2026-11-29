-- Run once per PostgreSQL cluster, before the first Django migration.
-- The role is cluster-wide (not database-local), so it is provisioned
-- separately from Django's database-scoped migration history.

DO $bootstrap_hms_app_role$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_catalog.pg_roles
        WHERE rolname = 'hms_app'
    ) THEN
        EXECUTE
            'CREATE ROLE hms_app '
            'NOLOGIN INHERIT '
            'NOSUPERUSER NOCREATEDB NOCREATEROLE '
            'NOREPLICATION NOBYPASSRLS';
    ELSE
        EXECUTE
            'ALTER ROLE hms_app '
            'NOLOGIN INHERIT '
            'NOSUPERUSER NOCREATEDB NOCREATEROLE '
            'NOREPLICATION NOBYPASSRLS';
    END IF;
END
$bootstrap_hms_app_role$;
