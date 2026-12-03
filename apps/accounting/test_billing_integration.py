"""Accounting-side integration foundation tests with synthetic snapshots.
These do not verify real clinical source records or production permissions.
"""
from dataclasses import replace
from decimal import Decimal
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from .billing_contract import BillingSourceSnapshot
from .billing_service import add_verified_source_item
from .models import Invoice, InvoiceItem, InvoiceStatus
from .ledger_services import add_invoice_item, issue_invoice


class BillingFoundationTests(TestCase):
    def setUp(self):
        self.hospital_id = uuid4()
        self.patient_id = uuid4()
        self.visit_id = uuid4()
        self.invoice = self.new_invoice()
        self.snapshot = BillingSourceSnapshot(
            source_kind="diagnostic", source_id=uuid4(),
            hospital_id=self.hospital_id, patient_id=self.patient_id,
            patient_visit_id=self.visit_id, department_id=uuid4(),
            description="Synthetic diagnostic charge", quantity=2,
            unit_price=Decimal("125.50"),
        )

    def new_invoice(self):
        return Invoice.objects.create(
            hospital_id=self.hospital_id, patient_id=self.patient_id,
            patient_visit_id=self.visit_id, created_by_hospital_user_id=uuid4(),
            invoice_number=str(uuid4()), subtotal=Decimal("0.00"),
            discount=Decimal("0.00"), total=Decimal("0.00"),
            amount_paid=Decimal("0.00"), status=InvoiceStatus.DRAFT,
            issued_at=timezone.now(),
        )

    def add(self, snapshot=None, invoice=None):
        return add_verified_source_item(
            invoice_id=(invoice or self.invoice).id,
            hospital_id=self.hospital_id,
            snapshot=self.snapshot if snapshot is None else snapshot,
        )

    def test_source_mapping_and_total(self):
        for kind, field in [("clinic", "appointment_id"),
                            ("diagnostic", "test_order_item_id"),
                            ("pharmacy", "medicine_sale_item_id")]:
            with self.subTest(kind=kind):
                snapshot = replace(self.snapshot, source_kind=kind, source_id=uuid4())
                item = self.add(snapshot)
                self.assertEqual(getattr(item, field), snapshot.source_id)
                self.assertEqual(item.line_total, Decimal("251.00"))
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.total, Decimal("753.00"))

    def test_duplicate_same_and_other_invoice(self):
        self.add()
        other = self.new_invoice()
        for invoice in (self.invoice, other):
            with self.assertRaises(ValidationError):
                self.add(invoice=invoice)
        self.assertEqual(InvoiceItem.objects.filter(hospital_id=self.hospital_id).count(), 1)
        other.refresh_from_db()
        self.assertEqual(other.total, Decimal("0.00"))

    def test_mismatched_references_and_unsupported_sources(self):
        for changes in ({"hospital_id": uuid4()}, {"patient_id": uuid4()},
                        {"patient_visit_id": None}, {"source_kind": "emergency"},
                        {"source_kind": "blood_bank"}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                self.add(replace(self.snapshot, **changes))
        self.assertFalse(self.invoice.items.exists())

    def test_issued_invoice_rejected(self):
        self.add()
        issue_invoice(invoice_id=self.invoice.id, hospital_id=self.hospital_id)
        with self.assertRaises(ValidationError):
            self.add(replace(self.snapshot, source_id=uuid4()))
        self.assertEqual(self.invoice.items.count(), 1)

    def test_amount_validation_and_aggregate_rollback(self):
        for changes in ({"quantity": 0}, {"unit_price": Decimal("1.001")}):
            with self.assertRaises(ValidationError):
                self.add(replace(self.snapshot, **changes))
        self.add(replace(self.snapshot, quantity=1, unit_price=Decimal("9999999999.99")))
        with self.assertRaises(ValidationError):
            self.add(replace(self.snapshot, source_id=uuid4()))
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.total, Decimal("9999999999.99"))
        self.assertEqual(self.invoice.items.count(), 1)

    def test_manual_service_remains_source_free(self):
        item = add_invoice_item(
            invoice_id=self.invoice.id, hospital_id=self.hospital_id,
            department_id=uuid4(), description="Manual charge", quantity=1,
            unit_price=Decimal("10.00"),
        )
        for field in ("appointment_id", "test_order_item_id", "medicine_sale_item_id",
                      "blood_issue_id", "emergency_case_id"):
            self.assertIsNone(getattr(item, field))
