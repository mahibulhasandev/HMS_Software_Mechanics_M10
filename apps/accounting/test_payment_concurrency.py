
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless
from uuid import uuid4

from django.db import (
    connection,
    connections,
    close_old_connections,
    transaction,
)
from django.test import Client, TransactionTestCase
from django.utils import timezone

from apps.accounting._test_helpers import (
    create_test_user,
    create_test_membership,
)
from apps.accounting.models import (
    Account,
    Invoice,
    Payment,
    Transaction,
)
from apps.hospitals.models import Hospital


@skipUnless(
    connection.vendor == "postgresql",
    "Concurrency tests require PostgreSQL.",
)
class PaymentConcurrencyTests(TransactionTestCase):

    URL = "/api/accounting/ledger/payments/"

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



    def setUp(self):
        self.hospital = Hospital.objects.create(
            name="Payment Concurrency Hospital",
            registration_number="PAY-CONC-HOSP",
            address="Test Address",
            phone="01700000000",
            email="payconc@example.test",
            timezone="Asia/Dhaka",
        )

        self.users = [
            create_test_user(
                email=f"payconc{i}@example.test"
            )
            for i in range(2)
        ]

        for user in self.users:
            create_test_membership(
                user=user,
                hospital=self.hospital,
                role="accountant",
                is_active=True,
            )

        self.accounts = [
            Account.objects.create(
                hospital_id=self.hospital.pk,
                name=f"Concurrency Account {i}",
                account_type="cash",
                account_number=f"PAY-CONC-ACC-{i}",
                opening_balance=Decimal("0.00"),
                is_active=True,
            )
            for i in range(2)
        ]

        self.invoices = [
            Invoice.objects.create(
                hospital_id=self.hospital.pk,
                created_by_hospital_user_id=uuid4(),
                invoice_number=f"PAY-CONC-INV-{i}",
                subtotal=Decimal("1000.00"),
                discount=Decimal("0.00"),
                total=Decimal("1000.00"),
                amount_paid=Decimal("0.00"),
                status="issued",
                issued_at=timezone.now(),
            )
            for i in range(2)
        ]

    def payload(self, index=0, **changes):
        data = {
            "payment_id": str(uuid4()),
            "invoice_id": str(self.invoices[index].pk),
            "account_id": str(self.accounts[index].pk),
            "amount": "700.00",
            "method": "cash",
            "reference_no": str(uuid4()),
        }
        data.update(changes)
        return data

    def worker(self, barrier, user, data, gate):
        close_old_connections()
        reached = False

        try:
            client = Client(raise_request_exception=True)
            client.force_login(user)

            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '10s'")
                cursor.execute("SET statement_timeout = '15s'")

            def synchronize(execute, sql, params, many, context):
                nonlocal reached
                query = str(sql).lower()

                if gate == "invoice":
                    matched = (
                        '"invoices"' in query
                        and "for update" in query
                    )
                else:
                    matched = 'insert into "payments"' in query

                if matched and not reached:
                    reached = True
                    barrier.wait(timeout=15)

                return execute(sql, params, many, context)

            with connection.execute_wrapper(synchronize):
                response = client.post(
                    self.URL,
                    data,
                    content_type="application/json",
                )

            if not reached:
                raise AssertionError(
                    "Expected concurrency SQL checkpoint not reached: "
                    + str(response.status_code)
                    + str(response.content[:300])
                )

            if response.status_code == 200:
                detail = response.json()["payment"]["id"]
            else:
                detail = response.content[:300].decode(
                    "utf-8", errors="replace"
                )

            return response.status_code, detail

        finally:
            if not reached:
                barrier.abort()

            connections.close_all()

    def race(self, first, second, same_user=False, gate="invoice"):
        barrier = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(
                    self.worker,
                    barrier,
                    self.users[0],
                    first,
                    gate,
                ),
                executor.submit(
                    self.worker,
                    barrier,
                    self.users[0 if same_user else 1],
                    second,
                    gate,
                ),
            ]

            return [
                future.result(timeout=45)
                for future in futures
            ]

    def assert_statuses(self, results, expected):
        self.assertCountEqual(
            [result[0] for result in results],
            expected,
            msg=str(results),
        )

    def assert_postings(self, expected_count):
        payments = Payment.objects.filter(
            hospital_id=self.hospital.pk
        )

        ledger = Transaction.objects.filter(
            hospital_id=self.hospital.pk
        )

        self.assertEqual(payments.count(), expected_count)
        self.assertEqual(ledger.count(), expected_count)

        for payment in payments:
            entry = ledger.get(payment_id=payment.pk)

            self.assertEqual(payment.kind, "payment")
            self.assertEqual(payment.status, "completed")
            self.assertEqual(entry.transaction_type, "income")
            self.assertEqual(entry.amount, payment.amount)
            self.assertEqual(entry.account_id, payment.account_id)

        for invoice in self.invoices:
            invoice.refresh_from_db()

            total = sum(
                payments.filter(
                    invoice_id=invoice.pk
                ).values_list("amount", flat=True),
                Decimal("0.00"),
            )

            self.assertEqual(invoice.amount_paid, total)
            self.assertLessEqual(total, invoice.total)

            expected_status = (
                "paid" if total == invoice.total
                else "partially_paid" if total > 0
                else "issued"
            )

            self.assertEqual(invoice.status, expected_status)

    def test_concurrent_overpayment(self):
        results = self.race(
            self.payload(),
            self.payload(),
        )

        self.assert_statuses(results, [200, 400])
        self.assert_postings(1)
        self.assertEqual(
            self.invoices[0].amount_paid,
            Decimal("700.00"),
        )

    def test_identical_payment_retry(self):
        data = self.payload()

        results = self.race(
            data, data.copy(), same_user=True
        )

        self.assert_statuses(results, [200, 200])
        self.assertEqual(results[0][1], results[1][1])
        self.assert_postings(1)

    def test_same_id_different_amount(self):
        first = self.payload(amount="300.00")
        second = dict(first, amount="400.00")

        results = self.race(
            first, second, same_user=True
        )

        self.assert_statuses(results, [200, 400])
        self.assert_postings(1)

    def test_valid_concurrent_partial_payments(self):
        results = self.race(
            self.payload(amount="400.00"),
            self.payload(amount="600.00"),
        )

        self.assert_statuses(results, [200, 200])
        self.assert_postings(2)
        self.assertEqual(self.invoices[0].status, "paid")
        self.assertEqual(
            self.invoices[0].amount_paid,
            Decimal("1000.00"),
        )

    def test_duplicate_electronic_reference(self):
        reference = str(uuid4())

        results = self.race(
            self.payload(
                0, method="bank_transfer",
                reference_no=reference,
            ),
            self.payload(
                1, method="bank_transfer",
                reference_no=reference,
            ),
            gate="insert",
        )

        self.assert_statuses(results, [200, 400])
        self.assert_postings(1)

    def test_same_payment_id_across_invoices(self):
        payment_id = str(uuid4())

        results = self.race(
            self.payload(0, payment_id=payment_id),
            self.payload(1, payment_id=payment_id),
            gate="insert",
        )

        self.assert_statuses(results, [200, 400])
        self.assert_postings(1)
