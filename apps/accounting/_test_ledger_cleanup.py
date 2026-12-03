"""Test-only ledger cleanup support for TransactionTestCase."""

from django.db import connection, transaction


class LedgerSafeCleanupMixin:

    def _fixture_teardown(self, *args, **kwargs):
        if connection.vendor != "postgresql":
            return super()._fixture_teardown(*args, **kwargs)

        database_name = str(connection.settings_dict["NAME"])

        if not database_name.startswith("test_"):
            raise RuntimeError(
                "Refusing cleanup outside a test database."
            )

        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT current_database()")

                if cursor.fetchone()[0] != database_name:
                    raise RuntimeError(
                        "Test database verification failed."
                    )

                cursor.execute("""
                    SELECT t.tgname, t.tgenabled
                    FROM pg_catalog.pg_trigger t
                    JOIN pg_catalog.pg_proc p
                        ON p.oid = t.tgfoid
                    WHERE t.tgrelid = 'public.transactions'::regclass
                    AND NOT t.tgisinternal
                    AND p.proname = 'accounting_block_ledger_change'
                    AND (t.tgtype & 32) = 32
                """)

                triggers = cursor.fetchall()

                if len(triggers) != 1:
                    raise RuntimeError(
                        "Expected exactly one ledger TRUNCATE trigger."
                    )

                trigger, enabled = triggers[0]

                if enabled != "O":
                    raise RuntimeError(
                        "Unexpected ledger trigger state."
                    )

                trigger = connection.ops.quote_name(trigger)

                cursor.execute(
                    f"ALTER TABLE public.transactions "
                    f"DISABLE TRIGGER {trigger}"
                )

            super()._fixture_teardown(*args, **kwargs)

            with connection.cursor() as cursor:
                cursor.execute(
                    f"ALTER TABLE public.transactions "
                    f"ENABLE TRIGGER {trigger}"
                )
