"""Opt-in PostgreSQL test runner for append-only Accounting ledgers.

Use only with disposable local test databases. Never install as production
middleware or change ledger migrations to support test cleanup.
"""
import os
import uuid
from unittest.mock import patch

from django.db import connections, transaction
from django.test.runner import DiscoverRunner


class LedgerSafeDiscoverRunner(DiscoverRunner):
    """Permit the affected Clinic test cleanup without changing ledger enforcement."""

    def run_tests(self, test_labels, **kwargs):
        if self.keepdb or self.parallel not in (0, 1):
            raise RuntimeError("Use a fresh, serial test database only.")
        if list(connections) != ["default"]:
            raise RuntimeError("Only the default database is supported.")
        conn = connections["default"]
        db = conn.settings_dict
        if db["ENGINE"] != "django.db.backends.postgresql":
            raise RuntimeError("PostgreSQL is required.")
        if str(db.get("HOST") or "").lower() not in {"localhost", "127.0.0.1", "::1"}:
            raise RuntimeError("An explicit local database host is required.")
        if any(os.environ.get(key) for key in ("PGHOSTADDR", "PGSERVICE")):
            raise RuntimeError("Unexpected libpq routing environment.")
        if any(key in db.get("OPTIONS", {}) for key in ("host", "hostaddr", "service", "dbname", "database")):
            raise RuntimeError("Unexpected database routing options.")
        if db["TEST"].get("MIRROR") or db["TEST"].get("MIGRATE") is False:
            raise RuntimeError("Test mirroring or disabled migrations are not supported.")
        if conn.connection is not None:
            raise RuntimeError("Run in a fresh process without an open database connection.")

        name = "test_hms_ledger_" + uuid.uuid4().hex
        # Read-only existence check using Django's maintenance connection.
        with conn._nodb_cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_database WHERE datname = %s", [name])
            if cursor.fetchone() is not None:
                raise RuntimeError("Generated test database already exists.")

        old_name = db["NAME"]
        old_test_name = db["TEST"].get("NAME")
        self._ledger_test_database = name
        self._ledger_flush_count = 0
        # Prevent even an accidental pre-test ORM connection to the normal DB.
        db["NAME"] = name
        db["TEST"]["NAME"] = name
        self.log("Disposable test database: " + name)
        try:
            return super().run_tests(test_labels, **kwargs)
        finally:
            conn.close()
            db["NAME"] = old_name
            db["TEST"]["NAME"] = old_test_name
            self.log(f"Verified Clinic ledger-safe cleanups: {self._ledger_flush_count}")
            self._ledger_test_database = None

    def run_suite(self, suite, **kwargs):
        # Scope the workaround to the one Clinic class with no ledger-aware
        # teardown. Accounting concurrency tests already manage their triggers.
        from apps.clinic.test_checkin import (
            PatientCheckInConcurrencyAndRollbackTests,
        )

        conn = connections["default"]
        name = getattr(self, "_ledger_test_database", None)
        if not name or conn.settings_dict["NAME"] != name:
            raise RuntimeError("Test database identity could not be established.")

        clinic_class = PatientCheckInConcurrencyAndRollbackTests
        original_teardown = clinic_class._fixture_teardown

        def guarded_teardown(test_case, *args, **teardown_kwargs):
            if conn.settings_dict["NAME"] != name:
                raise RuntimeError("Database identity changed.")
            # PostgreSQL transactional DDL restores the trigger on rollback
            # if cleanup or restoration fails.
            with transaction.atomic(using=conn.alias):
                with conn.cursor() as cursor:
                    cursor.execute("SELECT current_database(), current_user = session_user")
                    if cursor.fetchone() != (name, True):
                        raise RuntimeError("Unexpected database or active role.")
                    cursor.execute("""
                        SELECT tgenabled
                        FROM pg_trigger
                        WHERE tgrelid = 'public.transactions'::regclass
                          AND tgname = 'trg_transactions_no_truncate'
                          AND NOT tgisinternal
                    """)
                    if cursor.fetchone() != ("O",):
                        raise RuntimeError("Ledger trigger is absent or not normally enabled.")
                    cursor.execute("""
                        ALTER TABLE public.transactions
                        DISABLE TRIGGER trg_transactions_no_truncate
                    """)
                original_teardown(test_case, *args, **teardown_kwargs)
                with conn.cursor() as cursor:
                    cursor.execute("""
                        ALTER TABLE public.transactions
                        ENABLE TRIGGER trg_transactions_no_truncate
                    """)
                    cursor.execute("""
                        SELECT tgenabled FROM pg_trigger
                        WHERE tgrelid = 'public.transactions'::regclass
                          AND tgname = 'trg_transactions_no_truncate'
                          AND NOT tgisinternal
                    """)
                    if cursor.fetchone() != ("O",):
                        raise RuntimeError("Ledger trigger restoration failed.")
            self._ledger_flush_count += 1

        # No global flush patch: Accounting tests keep their own cleanup and
        # direct ledger security tests run with their normal trigger state.
        with patch.object(clinic_class, "_fixture_teardown", guarded_teardown):
            return super().run_suite(suite, **kwargs)
