import uuid
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounting.models import (
    Invoice,
    InvoiceItem,
    InvoiceItemStatus,
    InvoiceStatus,
)
from apps.core.models import ApprovalStatus, Employee, EmployeeRole, EmploymentStatus
from apps.diagnostic.models import (
    DiagnosticReport,
    DiagnosticTest,
    ReportDelivery,
    TestCategory,
    TestOrder,
    TestOrderItem,
)
from apps.diagnostic.services import (
    attach_test_order_to_invoice,
    issue_report_access_token,
    record_report_delivery,
    resolve_report_access_token,
    sync_report_release_for_order,
)
from apps.hospitals.models import Hospital
from apps.patients.models import Patient

User = get_user_model()


class DiagnosticInvoiceReleaseTests(TestCase):
    def setUp(self):
        self.hospital = Hospital.objects.create(
            name="Test Hospital",
            address="Test address",
            phone="+8801700000000",
            email="test@example.com",
        )
        self.patient = Patient.objects.create(
            hospital=self.hospital,
            patient_number="P-1001",
            first_name="Test",
            gender=Patient.Gender.OTHER,
            phone="+8801700000001",
        )
        self.category = TestCategory.objects.create(
            hospital_id=self.hospital.id,
            name="Pathology",
        )
        self.test = DiagnosticTest.objects.create(
            hospital_id=self.hospital.id,
            category=self.category,
            test_code="CBC",
            name="Complete Blood Count",
            price=Decimal("500.00"),
            sample_type="Blood",
            turnaround_hours=24,
        )
        self.order = TestOrder.objects.create(
            hospital_id=self.hospital.id,
            patient=self.patient,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        self.order_item = TestOrderItem.objects.create(
            hospital_id=self.hospital.id,
            test_order=self.order,
            diagnostic_test=self.test,
            price_at_order=Decimal("500.00"),
        )
        self.report = DiagnosticReport.objects.create(
            hospital_id=self.hospital.id,
            test_order=self.order,
            report_number="R-1001",
            summary="Verified report summary",
            status=DiagnosticReport.Status.VERIFIED,
            verified_at=timezone.now(),
        )
        self.invoice = Invoice.objects.create(
            hospital_id=self.hospital.id,
            patient_id=self.patient.id,
            patient_visit_id=None,
            created_by_hospital_user_id=uuid.uuid4(),
            invoice_number="INV-1001",
            subtotal=Decimal("500.00"),
            discount=Decimal("0.00"),
            total=Decimal("500.00"),
            amount_paid=Decimal("0.00"),
            status=InvoiceStatus.ISSUED,
            issued_at=timezone.now(),
        )
        self.invoice_item = InvoiceItem.objects.create(
            hospital_id=self.hospital.id,
            invoice=self.invoice,
            department_id=uuid.uuid4(),
            test_order_item_id=self.order_item.id,
            description="Complete Blood Count",
            quantity=1,
            unit_price=Decimal("500.00"),
            line_total=Decimal("500.00"),
            status=InvoiceItemStatus.ACTIVE,
        )

    def test_report_stays_locked_until_invoice_is_fully_paid(self):
        sync_report_release_for_order(self.order.id, self.hospital.id)
        self.report.refresh_from_db()
        self.assertIsNone(self.report.released_at)

        self.invoice.amount_paid = Decimal("500.00")
        self.invoice.status = InvoiceStatus.PAID
        self.invoice.save(update_fields=["amount_paid", "status"])
        sync_report_release_for_order(self.order.id, self.hospital.id)

        self.report.refresh_from_db()
        self.assertIsNotNone(self.report.released_at)

    def test_unverified_report_does_not_release_even_when_invoice_paid(self):
        self.report.status = DiagnosticReport.Status.DRAFT
        self.report.verified_at = None
        self.report.save(update_fields=["status", "verified_at"])

        self.invoice.amount_paid = Decimal("500.00")
        self.invoice.status = InvoiceStatus.PAID
        self.invoice.save(update_fields=["amount_paid", "status"])
        sync_report_release_for_order(self.order.id, self.hospital.id)

        self.report.refresh_from_db()
        self.assertIsNone(self.report.released_at)

    def test_phone_access_token_requires_released_report(self):
        with self.assertRaises(Exception):
            issue_report_access_token(self.report)

        self.invoice.amount_paid = Decimal("500.00")
        self.invoice.status = InvoiceStatus.PAID
        self.invoice.save(update_fields=["amount_paid", "status"])
        sync_report_release_for_order(self.order.id, self.hospital.id)
        self.report.refresh_from_db()

        token_record, raw_token = issue_report_access_token(self.report)
        resolved = resolve_report_access_token(raw_token)
        self.assertEqual(resolved.id, self.report.id)
        self.assertEqual(token_record.report_id, self.report.id)

    def test_test_order_items_can_be_attached_to_accounting_invoice(self):
        self.invoice_item.delete()
        invoice = Invoice.objects.create(
            hospital_id=self.hospital.id,
            patient_id=None,
            patient_visit_id=None,
            created_by_hospital_user_id=uuid.uuid4(),
            invoice_number="INV-1002",
            subtotal=Decimal("0.00"),
            discount=Decimal("0.00"),
            total=Decimal("0.00"),
            amount_paid=Decimal("0.00"),
            status=InvoiceStatus.DRAFT,
            issued_at=timezone.now(),
        )

        updated_invoice, created_items = attach_test_order_to_invoice(
            self.order,
            invoice.id,
            uuid.uuid4(),
        )
        updated_invoice.refresh_from_db()
        self.assertEqual(len(created_items), 1)
        self.assertEqual(updated_invoice.patient_id, self.patient.id)
        self.assertEqual(updated_invoice.subtotal, Decimal("500.00"))
        self.assertEqual(updated_invoice.total, Decimal("500.00"))
        self.assertEqual(created_items[0].test_order_item_id, self.order_item.id)

    def test_print_delivery_is_recorded_only_after_release(self):
        with self.assertRaises(Exception):
            record_report_delivery(self.report, ReportDelivery.Method.PRINTED)

        self.invoice.amount_paid = Decimal("500.00")
        self.invoice.status = InvoiceStatus.PAID
        self.invoice.save(update_fields=["amount_paid", "status"])
        sync_report_release_for_order(self.order.id, self.hospital.id)
        self.report.refresh_from_db()

        delivery = record_report_delivery(
            self.report,
            ReportDelivery.Method.PRINTED,
            delivered_to="Patient",
        )
        self.assertEqual(delivery.method, ReportDelivery.Method.PRINTED)


class DiagnosticSecurityAndRBACTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.hospital_a = Hospital.objects.create(
            name="Hospital Alpha",
            address="Dhaka",
            phone="+8801711111111",
            email="alpha@example.com",
        )
        self.hospital_b = Hospital.objects.create(
            name="Hospital Beta",
            address="Chattogram",
            phone="+8801722222222",
            email="beta@example.com",
        )

        self.patient_a = Patient.objects.create(
            hospital=self.hospital_a,
            patient_number="PA-01",
            first_name="Amina",
            gender=Patient.Gender.FEMALE,
            phone="+8801733333331",
        )
        self.patient_b = Patient.objects.create(
            hospital=self.hospital_b,
            patient_number="PB-01",
            first_name="Karim",
            gender=Patient.Gender.MALE,
            phone="+8801733333332",
        )

        self.category_a = TestCategory.objects.create(
            hospital_id=self.hospital_a.id,
            name="Hematology",
        )
        self.category_b = TestCategory.objects.create(
            hospital_id=self.hospital_b.id,
            name="Biochemistry",
        )

        self.test_a = DiagnosticTest.objects.create(
            hospital_id=self.hospital_a.id,
            category=self.category_a,
            test_code="CBC-A",
            name="CBC Alpha",
            price=Decimal("600.00"),
            sample_type="Blood",
            turnaround_hours=12,
        )
        self.order_a = TestOrder.objects.create(
            hospital_id=self.hospital_a.id,
            patient=self.patient_a,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        self.report_a = DiagnosticReport.objects.create(
            hospital_id=self.hospital_a.id,
            test_order=self.order_a,
            report_number="RA-001",
            summary="Draft summary",
            status=DiagnosticReport.Status.READY_FOR_VERIFICATION,
        )

        self.lab_tech_a = self._create_staff_user(
            email="lab_a@example.com",
            phone="+8801744444441",
            hospital=self.hospital_a,
            role=EmployeeRole.LAB_TECHNICIAN,
        )
        self.doctor_a = self._create_staff_user(
            email="doc_a@example.com",
            phone="+8801744444442",
            hospital=self.hospital_a,
            role=EmployeeRole.DOCTOR,
        )
        self.admin_a = self._create_staff_user(
            email="admin_a@example.com",
            phone="+8801744444443",
            hospital=self.hospital_a,
            role=EmployeeRole.HOSPITAL_ADMIN,
        )
        self.lab_tech_b = self._create_staff_user(
            email="lab_b@example.com",
            phone="+8801744444444",
            hospital=self.hospital_b,
            role=EmployeeRole.LAB_TECHNICIAN,
        )

    def _create_staff_user(self, email, phone, hospital, role):
        user = User.objects.create_user(
            email=email,
            phone=phone,
            password="StrongPassword123!",
        )
        Employee.objects.create(
            user=user,
            hospital_id=hospital.id,
            employee_id=f"EMP-{str(role)[:4].upper()}-{uuid.uuid4().hex[:6].upper()}",
            role=role,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        return user

    def test_cross_hospital_queryset_isolation(self):
        self.client.force_authenticate(user=self.lab_tech_b)
        response = self.client.get(
            "/api/diagnostic/test-categories/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        names = (
            [row["name"] for row in response.data]
            if isinstance(response.data, list)
            else [row["name"] for row in response.data.get("results", [])]
        )
        self.assertIn("Biochemistry", names)
        self.assertNotIn("Hematology", names)

    def test_cross_hospital_object_access_is_denied(self):
        self.client.force_authenticate(user=self.lab_tech_b)
        response = self.client.get(
            f"/api/diagnostic/test-categories/{self.category_a.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertIn(
            response.status_code,
            (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND),
        )

    def test_conflicting_hospital_ids_are_rejected(self):
        self.client.force_authenticate(user=self.lab_tech_a)
        response = self.client.post(
            "/api/diagnostic/test-categories/",
            data={"hospital_id": str(self.hospital_b.id), "name": "Conflict Category"},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertIn(
            response.status_code,
            (status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN),
        )

    def test_changing_hospital_ownership_on_update_is_blocked(self):
        self.client.force_authenticate(user=self.admin_a)
        response = self.client.patch(
            f"/api/diagnostic/test-categories/{self.category_a.id}/",
            data={"hospital_id": str(self.hospital_b.id)},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_only_verifier_role_can_verify_report(self):
        self.client.force_authenticate(user=self.lab_tech_a)
        forbidden_resp = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{self.report_a.id}/verify/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(forbidden_resp.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.doctor_a)
        allowed_resp = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{self.report_a.id}/verify/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(allowed_resp.status_code, status.HTTP_200_OK)
        self.report_a.refresh_from_db()
        self.assertEqual(self.report_a.status, DiagnosticReport.Status.VERIFIED)

    def test_only_hospital_admin_can_delete_diagnostic_records(self):
        deletable_category = TestCategory.objects.create(
            hospital_id=self.hospital_a.id,
            name="Temporary Category",
        )

        self.client.force_authenticate(user=self.lab_tech_a)
        forbidden_resp = self.client.delete(
            f"/api/diagnostic/test-categories/{deletable_category.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(forbidden_resp.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.admin_a)
        allowed_resp = self.client.delete(
            f"/api/diagnostic/test-categories/{deletable_category.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(allowed_resp.status_code, status.HTTP_204_NO_CONTENT)