"""Real source tests in the sandbox test database; no production-role claim."""
from decimal import Decimal
from unittest import skipUnless
from uuid import uuid4

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.utils import timezone

from .diagnostic_billing_adapter import add_diagnostic_billing_item
from .models import AccountingMembership, Invoice, InvoiceItem, InvoiceStatus
from .ledger_services import issue_invoice


@skipUnless(all(apps.is_installed('apps.' + n) for n in ('core', 'diagnostic', 'patients')), 'Integrated apps required')
class DiagnosticBillingAdapterTests(TestCase):
    def setUp(self):
        from apps.core.models import Department, DepartmentType, Employee
        from apps.diagnostic.models import DiagnosticTest, TestCategory, TestOrder, TestOrderItem
        from apps.hospitals.models import Hospital
        from apps.patients.models import Patient

        self.hospital = Hospital.objects.create(
            name='Billing Adapter Hospital', registration_number=str(uuid4()),
            address='Test address', phone='01700000001', email='hospital@example.test', timezone='Asia/Dhaka',
        )
        self.patient = Patient.objects.create(
            hospital=self.hospital, patient_number='P-001', first_name='Test Patient',
            gender=Patient.Gender.MALE, phone='01700000002',
        )
        self.user = get_user_model().objects.create_user(email='adapter@example.test')
        self.membership = AccountingMembership.objects.create(
            user=self.user, hospital=self.hospital, role=AccountingMembership.Role.ACCOUNTANT,
        )
        Employee.objects.create(
            user=self.user, hospital=self.hospital, employee_id='ACC-001',
            designation='Accountant', role='accountant', approval_status='approved', employment_status='active',
        )
        self.department = Department.objects.create(
            hospital=self.hospital, name='Laboratory', department_type=DepartmentType.DIAGNOSTIC,
        )
        cat = TestCategory.objects.create(hospital_id=self.hospital.id, name='Pathology')
        self.test = DiagnosticTest.objects.create(
            hospital_id=self.hospital.id, category=cat, test_code='CBC', name='CBC',
            price=Decimal('1500.00'), sample_type='Blood', turnaround_hours=24,
        )
        self.order = TestOrder.objects.create(
            hospital_id=self.hospital.id, patient=self.patient, source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        self.item = TestOrderItem.objects.create(
            hospital_id=self.hospital.id, test_order=self.order, diagnostic_test=self.test,
            price_at_order=Decimal('1200.00'),
        )
        self.invoice = self.new_invoice()

    def new_invoice(self):
        return Invoice.objects.create(
            hospital_id=self.hospital.id, patient_id=self.patient.id,
            created_by_hospital_user_id=self.membership.actor_uuid,
            invoice_number=str(uuid4()), subtotal=Decimal('0.00'), discount=Decimal('0.00'),
            total=Decimal('0.00'), amount_paid=Decimal('0.00'), status=InvoiceStatus.DRAFT,
            issued_at=timezone.now(),
        )

    def add(self, **changes):
        kwargs = dict(user=self.user, hospital_id=self.hospital.id, invoice_id=self.invoice.id,
                      source_id=self.item.id, department_id=self.department.id)
        kwargs.update(changes)
        return add_diagnostic_billing_item(**kwargs)

    def assert_empty(self):
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.total, Decimal('0.00'))
        self.assertFalse(self.invoice.items.exists())

    def test_actual_source_price_snapshot(self):
        line = self.add()
        self.invoice.refresh_from_db()
        self.assertEqual(line.test_order_item_id, self.item.id)
        self.assertEqual(line.unit_price, Decimal('1200.00'))
        self.assertEqual(line.quantity, 1)
        self.assertEqual(line.department_id, self.department.id)
        self.assertEqual(self.invoice.total, Decimal('1200.00'))

    def test_duplicate_same_and_other_invoice(self):
        self.add()
        other = self.new_invoice()
        for invoice in (self.invoice, other):
            with self.assertRaises(ValidationError):
                self.add(invoice_id=invoice.id)
        self.assertEqual(InvoiceItem.objects.filter(test_order_item_id=self.item.id).count(), 1)
        other.refresh_from_db()
        self.assertEqual(other.total, Decimal('0.00'))

    def test_cancelled_order_and_item(self):
        from apps.diagnostic.models import TestOrder, TestOrderItem
        self.order.status = TestOrder.Status.CANCELLED
        self.order.save(update_fields=['status'])
        with self.assertRaises(ValidationError):
            self.add()
        self.order.status = TestOrder.Status.PENDING
        self.order.save(update_fields=['status'])
        self.item.status = TestOrderItem.Status.CANCELLED
        self.item.save(update_fields=['status'])
        with self.assertRaises(ValidationError):
            self.add()
        self.assert_empty()

    def test_missing_source_and_other_tenant(self):
        with self.assertRaises(ValidationError):
            self.add(source_id=uuid4())
        self.item.hospital_id = uuid4()
        self.item.save(update_fields=['hospital_id'])
        with self.assertRaises(ValidationError):
            self.add()
        self.assert_empty()

    def test_invalid_department(self):
        from apps.core.models import DepartmentType
        with self.assertRaises(ValidationError):
            self.add(department_id=uuid4())
        self.department.department_type = DepartmentType.PHARMACY
        self.department.save(update_fields=['department_type'])
        with self.assertRaises(ValidationError):
            self.add()
        self.department.department_type = DepartmentType.DIAGNOSTIC
        self.department.is_active = False
        self.department.save(update_fields=['department_type', 'is_active'])
        with self.assertRaises(ValidationError):
            self.add()
        self.assert_empty()

    def test_patient_and_visit_mismatch(self):
        self.invoice.patient_id = uuid4()
        self.invoice.save(update_fields=['patient_id'])
        with self.assertRaises(ValidationError):
            self.add()
        self.invoice.patient_id = self.patient.id
        self.invoice.patient_visit_id = uuid4()
        self.invoice.save(update_fields=['patient_id', 'patient_visit_id'])
        with self.assertRaises(ValidationError):
            self.add()
        self.assert_empty()

    def test_unauthorized_user_and_inactive_membership(self):
        outsider = get_user_model().objects.create_user(email='outsider@example.test')
        with self.assertRaises(PermissionDenied):
            self.add(user=outsider)
        self.membership.is_active = False
        self.membership.save(update_fields=['is_active'])
        with self.assertRaises(PermissionDenied):
            self.add()
        self.assert_empty()

    def test_issued_invoice(self):
        self.add()
        issue_invoice(invoice_id=self.invoice.id, hospital_id=self.hospital.id)
        with self.assertRaises(ValidationError):
            self.add()
        self.assertEqual(self.invoice.items.count(), 1)
