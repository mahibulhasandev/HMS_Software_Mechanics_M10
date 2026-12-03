"""Internal pilot tests using real models, not production role validation."""
from decimal import Decimal
from unittest import skipUnless
from uuid import uuid4
from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.utils import timezone
from .department_billing_adapters import add_clinic_billing_item, add_pharmacy_sale
from .models import AccountingMembership, Invoice, InvoiceStatus
from .ledger_services import issue_invoice


class FixtureBase(TestCase):
    def setUp(self):
        from apps.core.models import Department, Employee
        from apps.hospitals.models import Hospital
        from apps.patients.models import Patient
        self.hospital = Hospital.objects.create(name="Billing hospital", registration_number=str(uuid4()),
            address="Test", phone="01700000001", email="hospital@example.test", timezone="Asia/Dhaka")
        self.patient = Patient.objects.create(hospital=self.hospital, patient_number="P1", first_name="Patient",
            gender=Patient.Gender.MALE, phone="01700000002")
        self.user = get_user_model().objects.create_user(email="accountant@example.test")
        self.membership = AccountingMembership.objects.create(user=self.user, hospital=self.hospital,
            role=AccountingMembership.Role.ACCOUNTANT)
        Employee.objects.create(user=self.user, hospital=self.hospital, employee_id="A1", designation="Accountant",
            role="accountant", approval_status="approved", employment_status="active")
        self.department = Department.objects.create(hospital=self.hospital, name=self.kind, department_type=self.kind)

    def new_invoice(self, visit=None):
        return Invoice.objects.create(hospital_id=self.hospital.id, patient_id=self.patient.id,
            patient_visit_id=visit.id if visit else None, created_by_hospital_user_id=self.membership.actor_uuid,
            invoice_number=str(uuid4()), subtotal=0, discount=0, total=0, amount_paid=0,
            status=InvoiceStatus.DRAFT, issued_at=timezone.now())

    def new_visit(self):
        from apps.patients.models import PatientVisit
        return PatientVisit.objects.create(hospital=self.hospital, patient=self.patient,
            visit_number=str(uuid4()), visit_type=PatientVisit.VisitType.OPD,
            status=PatientVisit.Status.COMPLETED, visit_date=timezone.now())

    def call(self, **changes):
        kwargs = dict(user=self.user, hospital_id=self.hospital.id, invoice_id=self.invoice.id,
            source_id=self.source.id, department_id=self.department.id)
        kwargs.update(changes)
        return self.adapter(**kwargs)

    def empty(self):
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.total, 0)
        self.assertFalse(self.invoice.items.exists())


@skipUnless(all(apps.is_installed('apps.'+n) for n in ('core','patients','clinic','doctors')), 'Integrated apps required')
class ClinicBillingTests(FixtureBase):
    kind = 'clinical'
    adapter = staticmethod(add_clinic_billing_item)
    def setUp(self):
        super().setUp()
        from apps.core.models import Employee
        from apps.doctors.models import Doctor, DoctorDepartment
        from apps.clinic.models import Appointment, Consultation
        self.visit = self.new_visit()
        dept = DoctorDepartment.objects.create(hospital=self.hospital, name='OPD')
        doctor_user = get_user_model().objects.create_user(email='doctor@example.test')
        emp = Employee.objects.create(user=doctor_user, hospital=self.hospital, department=self.department,
            employee_id='D1', designation='Doctor', role='doctor', approval_status='approved')
        self.doctor = Doctor.objects.create(hospital=self.hospital, department=dept, employee=emp,
            doctor_code='D1', first_name='Doctor', gender='male', phone='01700000003', consultation_fee=Decimal('800.00'))
        self.source = Appointment.objects.create(hospital=self.hospital, patient=self.patient, doctor=self.doctor,
            patient_visit=self.visit, appointment_date=timezone.localdate(), appointment_time=timezone.now().time(),
            status=Appointment.Status.COMPLETED)
        Consultation.objects.create(hospital=self.hospital, patient_visit=self.visit, doctor=self.doctor, appointment=self.source)
        self.invoice = self.new_invoice(self.visit)

    def test_current_fee_and_duplicate(self):
        line = self.call()
        self.assertEqual(line.appointment_id, self.source.id)
        self.assertEqual(line.unit_price, Decimal('800.00'))
        self.doctor.consultation_fee = Decimal('900.00')
        self.doctor.save(update_fields=['consultation_fee'])
        with self.assertRaises(ValidationError): self.call(invoice_id=self.new_invoice(self.visit).id)
        line.refresh_from_db()
        self.assertEqual(line.unit_price, Decimal('800.00'))

    def test_status_and_followup(self):
        from apps.clinic.models import Appointment
        from apps.patients.models import PatientVisit
        for state in ('pending','cancelled','no_show','checked_in'):
            self.source.status = state
            self.source.save(update_fields=['status'])
            with self.assertRaises(ValidationError): self.call()
        self.source.status = Appointment.Status.COMPLETED
        self.source.save(update_fields=['status'])
        self.visit.visit_type = PatientVisit.VisitType.FOLLOW_UP
        self.visit.save(update_fields=['visit_type'])
        with self.assertRaises(ValidationError): self.call()
        self.empty()

    def test_wrong_department_and_visit(self):
        with self.assertRaises(ValidationError): self.call(department_id=uuid4())
        with self.assertRaises(ValidationError): self.call(invoice_id=self.new_invoice().id)
        self.empty()

    def test_access_and_missing_source(self):
        with self.assertRaises(ValidationError): self.call(source_id=uuid4())
        outsider = get_user_model().objects.create_user(email='other@example.test')
        with self.assertRaises(PermissionDenied): self.call(user=outsider)
        self.empty()

    def test_issued_invoice(self):
        self.call()
        issue_invoice(invoice_id=self.invoice.id, hospital_id=self.hospital.id)
        with self.assertRaises(ValidationError): self.call()
        self.assertEqual(self.invoice.items.count(), 1)


@skipUnless(all(apps.is_installed('apps.'+n) for n in ('core','patients','clinic','pharmacy')), 'Integrated apps required')
class PharmacyBillingTests(FixtureBase):
    kind = 'pharmacy'
    adapter = staticmethod(add_pharmacy_sale)
    def setUp(self):
        super().setUp()
        from apps.pharmacy.models import MedicineCategory, Medicine, MedicineBatch, MedicineSale, MedicineSaleItem
        from datetime import timedelta
        cat = MedicineCategory.objects.create(hospital=self.hospital, name='Category')
        med = Medicine.objects.create(hospital=self.hospital, category=cat, medicine_code='M1', name='Medicine', selling_price=99)
        self.batch = MedicineBatch.objects.create(hospital=self.hospital, medicine=med, batch_number='B1',
            expiry_date=timezone.localdate()+timedelta(days=30), quantity_received=20, quantity_available=10,
            purchase_price=5, selling_price=99)
        self.source = MedicineSale.objects.create(hospital=self.hospital, patient=self.patient, sale_number='S1',
            sale_date=timezone.now(), subtotal=50, total_amount=50, status=MedicineSale.Status.COMPLETED)
        self.item1 = MedicineSaleItem.objects.create(hospital=self.hospital, sale=self.source, batch=self.batch,
            quantity=2, unit_price=10, total_price=20)
        self.item2 = MedicineSaleItem.objects.create(hospital=self.hospital, sale=self.source, batch=self.batch,
            quantity=3, unit_price=10, total_price=30)
        self.invoice = self.new_invoice()

    def test_whole_sale_recorded_price_no_stock_changes(self):
        lines = self.call()
        self.assertEqual({l.medicine_sale_item_id for l in lines}, {self.item1.id,self.item2.id})
        self.invoice.refresh_from_db(); self.batch.refresh_from_db(); self.source.refresh_from_db()
        self.assertEqual(self.invoice.total, Decimal('50.00'))
        self.assertEqual(self.batch.quantity_available, 10)
        self.assertIsNone(self.source.invoice_id)
        self.assertTrue(all(l.unit_price == Decimal('10.00') for l in lines))

    def test_duplicate_and_atomic_rollback(self):
        self.call()
        other = self.new_invoice()
        for invoice in (self.invoice, other):
            with self.assertRaises(ValidationError): self.call(invoice_id=invoice.id)
        self.assertEqual(self.invoice.items.count(),2)
        self.assertFalse(other.items.exists())

    def test_partial_insert_rolls_back_on_later_duplicate(self):
        from .billing_contract import BillingSourceSnapshot
        from .billing_service import add_verified_source_item
        second = max((self.item1, self.item2), key=lambda row: row.id)
        other = self.new_invoice()
        add_verified_source_item(invoice_id=other.id, hospital_id=self.hospital.id,
            snapshot=BillingSourceSnapshot(source_kind='pharmacy', source_id=second.id,
                hospital_id=self.hospital.id, patient_id=self.patient.id, patient_visit_id=None,
                department_id=self.department.id, description='Existing charge', quantity=second.quantity,
                unit_price=Decimal('10.00')))
        with self.assertRaises(ValidationError): self.call()
        self.empty()
        self.assertEqual(other.items.count(), 1)

    def test_prescription_visit_validation(self):
        from apps.clinic.models import Consultation, Prescription, PrescriptionItem
        from apps.doctors.models import Doctor, DoctorDepartment
        visit = self.new_visit()
        dept = DoctorDepartment.objects.create(hospital=self.hospital, name='OPD')
        doctor = Doctor.objects.create(hospital=self.hospital, department=dept,
            doctor_code='D1', first_name='Doctor', gender='male', phone='01700000003')
        consult = Consultation.objects.create(hospital=self.hospital, patient_visit=visit, doctor=doctor)
        rx = Prescription.objects.create(hospital=self.hospital, consultation=consult)
        rx_item = PrescriptionItem.objects.create(hospital=self.hospital, prescription=rx,
            medicine_id=self.batch.medicine_id, dosage='1', frequency='daily', duration_days=2, quantity=2)
        self.source.prescription = rx; self.source.save(update_fields=['prescription'])
        self.item1.prescription_item = rx_item; self.item1.save(update_fields=['prescription_item'])
        with self.assertRaises(ValidationError): self.call()
        self.empty()
        self.invoice = self.new_invoice(visit)
        self.assertEqual(len(self.call()), 2)
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.total, Decimal('50.00'))

    def test_discount_and_bad_totals(self):
        self.item2.discount = 1; self.item2.save(update_fields=['discount'])
        with self.assertRaises(ValidationError): self.call()
        self.item2.discount = 0; self.item2.total_price = 31; self.item2.save(update_fields=['discount','total_price'])
        with self.assertRaises(ValidationError): self.call()
        self.item2.total_price = 30; self.item2.save(update_fields=['total_price'])
        self.source.total_amount = 49; self.source.save(update_fields=['total_amount'])
        with self.assertRaises(ValidationError): self.call()
        self.empty()

    def test_status_patient_and_link(self):
        for state in ('draft','cancelled'):
            self.source.status = state; self.source.save(update_fields=['status'])
            with self.assertRaises(ValidationError): self.call()
        self.source.status = 'completed'; self.source.patient = None; self.source.save(update_fields=['status','patient'])
        with self.assertRaises(ValidationError): self.call()
        self.source.patient = self.patient; self.source.invoice_id = uuid4(); self.source.save(update_fields=['patient','invoice_id'])
        with self.assertRaises(ValidationError): self.call()
        self.empty()

    def test_wrong_department_visit_and_access(self):
        with self.assertRaises(ValidationError): self.call(department_id=uuid4())
        with self.assertRaises(ValidationError): self.call(invoice_id=self.new_invoice(self.new_visit()).id)
        outsider = get_user_model().objects.create_user(email='other@example.test')
        with self.assertRaises(PermissionDenied): self.call(user=outsider)
        self.empty()

    def test_issued_invoice(self):
        self.call()
        issue_invoice(invoice_id=self.invoice.id, hospital_id=self.hospital.id)
        with self.assertRaises(ValidationError): self.call()
        self.assertEqual(self.invoice.items.count(),2)
