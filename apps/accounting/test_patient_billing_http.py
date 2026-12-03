from uuid import uuid4

from django.db import connection, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounting._test_helpers import create_test_user, create_test_membership
from apps.accounting.models import Invoice
from apps.hospitals.models import Hospital
from apps.patients.models import Patient, PatientVisit


class PatientBillingHTTPTests(TestCase):
    URL = "/api/accounting/ledger/invoices/"

    @classmethod
    def setUpTestData(cls):
        cls.a = Hospital.objects.create(name="Billing A", registration_number="BILL-A")
        cls.b = Hospital.objects.create(name="Billing B", registration_number="BILL-B")
        cls.user = create_test_user(email="patientbilling@example.test")
        cls.staff = create_test_user(email="patientbillingstaff@example.test")
        create_test_membership(user=cls.user, hospital=cls.a, role="accountant", is_active=True)
        create_test_membership(user=cls.staff, hospital=cls.a, role="staff", is_active=True)
        cls.p = cls.make_patient(cls.a, "A1")
        cls.other_p = cls.make_patient(cls.a, "A2")
        cls.foreign_p = cls.make_patient(cls.b, "B1")
        cls.v = cls.make_visit(cls.a, cls.p, "V1")
        cls.other_v = cls.make_visit(cls.a, cls.other_p, "V2")
        cls.foreign_v = cls.make_visit(cls.b, cls.foreign_p, "V3")

    @classmethod
    def make_patient(cls, hospital, number):
        return Patient.objects.create(hospital=hospital, patient_number=number,
            first_name="Test", gender="other", phone="01234567890")

    @classmethod
    def make_visit(cls, hospital, patient, number):
        return PatientVisit.objects.create(hospital=hospital, patient=patient,
            visit_number=number, visit_date=timezone.now())

    def setUp(self):
        self.client.force_login(self.user)

    def post(self, expected, **fields):
        number = str(uuid4())
        response = self.client.post(self.URL, {"invoice_number": number, **fields},
            content_type="application/json")
        self.assertEqual(response.status_code, expected, response.content)
        if expected == 201:
            invoice = Invoice.objects.get(invoice_number=number)
            self.assertEqual(invoice.hospital_id, self.a.pk)
            return invoice, response.json()["invoice"]
        self.assertFalse(Invoice.objects.filter(invoice_number=number).exists())
        return response.json()

    def test_patient_only(self):
        invoice, body = self.post(201, patient_id=str(self.p.pk))
        self.assertEqual(invoice.patient_id, self.p.pk)
        self.assertIsNone(invoice.patient_visit_id)
        self.assertEqual(body["patient_id"], str(self.p.pk))
        self.assertIsNone(body["patient_visit_id"])

    def test_patient_and_visit(self):
        invoice, body = self.post(201, patient_id=str(self.p.pk), patient_visit_id=str(self.v.pk))
        self.assertEqual(invoice.patient_id, self.p.pk)
        self.assertEqual(invoice.patient_visit_id, self.v.pk)
        self.assertEqual(body["patient_visit_id"], str(self.v.pk))
        rows = self.client.get(self.URL).json()["invoices"]
        self.assertEqual(rows[0]["patient_visit_id"], str(self.v.pk))

    def test_legacy_and_null_references(self):
        for fields in ({}, {"patient_id": None, "patient_visit_id": None}):
            with self.subTest(fields=fields):
                invoice, _ = self.post(201, **fields)
                self.assertIsNone(invoice.patient_id)
                self.assertIsNone(invoice.patient_visit_id)

    def test_visit_requires_patient(self):
        self.post(400, patient_visit_id=str(self.v.pk))

    def test_nonexistent_and_foreign_patient_same_error(self):
        self.assertEqual(self.post(400, patient_id=str(uuid4())),
                         self.post(400, patient_id=str(self.foreign_p.pk)))

    def test_nonexistent_visit(self):
        self.post(400, patient_id=str(self.p.pk), patient_visit_id=str(uuid4()))

    def test_wrong_patient_visit(self):
        self.post(400, patient_id=str(self.p.pk), patient_visit_id=str(self.other_v.pk))

    def test_cross_hospital_visit(self):
        self.post(400, patient_id=str(self.p.pk), patient_visit_id=str(self.foreign_v.pk))

    def test_invalid_uuid(self):
        for fields in ({"patient_id": "invalid"}, {"patient_id": str(self.p.pk), "patient_visit_id": "invalid"}):
            with self.subTest(fields=fields):
                self.post(400, **fields)

    def test_staff_cannot_create(self):
        self.client.force_login(self.staff)
        self.post(403, patient_id=str(self.p.pk))

    def test_header_cannot_switch_hospital(self):
        response = self.client.post(self.URL, {"invoice_number": "SPOOF-BILL", "patient_id": str(self.foreign_p.pk)},
            content_type="application/json", HTTP_X_HOSPITAL_ID=str(self.b.pk))
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Invoice.objects.filter(invoice_number="SPOOF-BILL").exists())

    def test_function_without_tenant_or_with_mismatched_membership_denied(self):
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL ROLE hms_app")
                try:
                    for user_id, hospital_id in (("", ""), (str(self.user.pk), str(self.b.pk))):
                        cursor.execute("SELECT set_config('app.user_id', %s, true), set_config('app.hospital_id', %s, true)", [user_id, hospital_id])
                        cursor.execute("SELECT public.accounting_patient_reference_valid(%s::uuid, NULL)", [str(self.foreign_p.pk)])
                        self.assertFalse(cursor.fetchone()[0])
                finally:
                    cursor.execute("RESET ROLE")
                    cursor.execute("SELECT set_config('app.user_id', '', true), set_config('app.hospital_id', '', true)")

    def test_no_direct_patient_table_select_grants(self):
        with connection.cursor() as cursor:
            for table in ("public.patients", "public.patient_visits"):
                cursor.execute("SELECT has_table_privilege('hms_app', %s, 'SELECT')", [table])
                self.assertFalse(cursor.fetchone()[0])
