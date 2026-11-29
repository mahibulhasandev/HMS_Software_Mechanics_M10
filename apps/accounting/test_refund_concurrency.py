
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless

from django.core.exceptions import ValidationError
from django.db import (
    close_old_connections,
    connection,
    connections,
)
from django.test import TransactionTestCase
from django.utils import timezone

from apps.accounting.models import (
    Account,
    Invoice,
    Payment,
    Transaction,
)
from apps.accounting.services import (
    process_payment,
    process_refund,
)


@skipUnless(
    connection.vendor == "postgresql",
    "Concurrency tests require PostgreSQL.",
)
class RefundConcurrencyTests(TransactionTestCase):

    def _fixture_teardown(self):
        """
        Temporarily disable user-defined triggers only
        while Django flushes the isolated test database.
        """

        if connection.vendor != "postgresql":
            return super()._fixture_teardown()

        table = connection.ops.quote_name(
            Transaction._meta.db_table
        )

        with connection.cursor() as cursor:
            cursor.execute(
                f"ALTER TABLE {table} DISABLE TRIGGER USER"
            )

        try:
            super()._fixture_teardown()

        finally:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"ALTER TABLE {table} ENABLE TRIGGER USER"
                )

    def setUp(self):
        self.hospital_id = uuid.uuid4()
        self.user_id = uuid.uuid4()

        account_type = list(
            Account._meta.get_field(
                "account_type"
            ).flatchoices
        )[0][0]

        self.account = Account.objects.create(
            hospital_id=self.hospital_id,
            name="Concurrency Test Account",
            account_type=account_type,
            account_number="CONC-ACC-001",
            opening_balance=Decimal("0.00"),
            is_active=True,
        )

        self.invoice = Invoice.objects.create(
            hospital_id=self.hospital_id,
            created_by_hospital_user_id=self.user_id,
            invoice_number="INV-CONC-001",
            subtotal=Decimal("1000.00"),
            discount=Decimal("0.00"),
            total=Decimal("1000.00"),
            amount_paid=Decimal("0.00"),
            status="issued",
            issued_at=timezone.now(),
        )

        self.original = process_payment(
            payment_id=uuid.uuid4(),
            hospital_id=self.hospital_id,
            invoice_id=self.invoice.id,
            account_id=self.account.id,
            received_by_hospital_user_id=self.user_id,
            amount="1000.00",
            method="cash",
            reference_no="CONC-ORIGINAL-001",
        )

    def _refund_worker(
        self,
        barrier,
        refund_id,
        amount,
        reference_no,
    ):
        close_old_connections()

        try:
            barrier.wait(timeout=15)

            refund = process_refund(
                refund_id=refund_id,
                hospital_id=self.hospital_id,
                original_payment_id=self.original.id,
                received_by_hospital_user_id=self.user_id,
                amount=amount,
                method="cash",
                reference_no=reference_no,
            )

            return ("success", str(refund.id), None)

        except ValidationError as exc:
            return ("rejected", None, str(exc))

        finally:
            connections.close_all()

    def test_concurrent_over_refunds_cannot_exceed_balance(self):
        barrier = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(
                    self._refund_worker,
                    barrier,
                    uuid.uuid4(),
                    "700.00",
                    f"CONCURRENT-REF-{i}",
                )
                for i in range(2)
            ]

            results = [
                future.result(timeout=30)
                for future in futures
            ]

        statuses = [result[0] for result in results]

        self.assertCountEqual(
            statuses,
            ["success", "rejected"],
        )

        rejected = next(
            result for result in results
            if result[0] == "rejected"
        )

        self.assertIn(
            "Refund exceeds available refundable balance.",
            rejected[2],
        )

        self.invoice.refresh_from_db()

        self.assertEqual(
            self.invoice.amount_paid,
            Decimal("300.00"),
        )

        self.assertEqual(
            Payment.objects.filter(
                kind="refund"
            ).count(),
            1,
        )

        self.assertEqual(
            Transaction.objects.filter(
                transaction_type="refund"
            ).count(),
            1,
        )

    def test_concurrent_same_refund_retry_creates_one_record(self):
        barrier = Barrier(2)
        refund_id = uuid.uuid4()

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(
                    self._refund_worker,
                    barrier,
                    refund_id,
                    "300.00",
                    "CONCURRENT-SAME-REF",
                )
                for _ in range(2)
            ]

            results = [
                future.result(timeout=30)
                for future in futures
            ]

        self.assertEqual(
            [result[0] for result in results],
            ["success", "success"],
        )

        self.assertEqual(
            results[0][1],
            results[1][1],
        )

        self.invoice.refresh_from_db()

        self.assertEqual(
            self.invoice.amount_paid,
            Decimal("700.00"),
        )

        self.assertEqual(
            Payment.objects.filter(
                kind="refund"
            ).count(),
            1,
        )

        self.assertEqual(
            Transaction.objects.filter(
                transaction_type="refund"
            ).count(),
            1,
        )