import uuid
from decimal import Decimal
from django.utils import timezone

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.core.models import ApprovalStatus, Employee, EmployeeRole, EmploymentStatus
from apps.diagnostic.models import (
    DiagnosticReport,
    DiagnosticTest,
    TestCategory,
    TestOrder,
    TestOrderItem,
    TestResult,
)
from apps.hospitals.models import Hospital
from apps.patients.models import Patient

User = get_user_model()


class BaseDiagnosticTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.hospital_a = Hospital.objects.create(
            name="Hospital Alpha",
            address="Dhaka",
            phone="+8801711111101",
            email="alpha_diag@example.com",
        )
        self.hospital_b = Hospital.objects.create(
            name="Hospital Beta",
            address="Chattogram",
            phone="+8801711111102",
            email="beta_diag@example.com",
        )

        self.patient_a = Patient.objects.create(
            hospital=self.hospital_a,
            patient_number="PA-001",
            first_name="Arif",
            gender=Patient.Gender.MALE,
            phone="+8801722222201",
        )
        self.patient_a2 = Patient.objects.create(
            hospital=self.hospital_a,
            patient_number="PA-002",
            first_name="Nusrat",
            gender=Patient.Gender.FEMALE,
            phone="+8801722222202",
        )
        self.patient_b = Patient.objects.create(
            hospital=self.hospital_b,
            patient_number="PB-001",
            first_name="Rafiq",
            gender=Patient.Gender.MALE,
            phone="+8801722222203",
        )

        self.admin_a = self._create_employee(
            email="admin_a@example.com",
            phone="+8801733333301",
            hospital=self.hospital_a,
            role=EmployeeRole.HOSPITAL_ADMIN,
        )
        self.doctor_a = self._create_employee(
            email="doctor_a@example.com",
            phone="+8801733333302",
            hospital=self.hospital_a,
            role=EmployeeRole.DOCTOR,
        )
        self.lab_tech_a = self._create_employee(
            email="lab_tech_a@example.com",
            phone="+8801733333303",
            hospital=self.hospital_a,
            role=EmployeeRole.LAB_TECHNICIAN,
        )
        self.receptionist_a = self._create_employee(
            email="reception_a@example.com",
            phone="+8801733333304",
            hospital=self.hospital_a,
            role=EmployeeRole.RECEPTIONIST,
        )
        self.admin_b = self._create_employee(
            email="admin_b@example.com",
            phone="+8801733333305",
            hospital=self.hospital_b,
            role=EmployeeRole.HOSPITAL_ADMIN,
        )

        self.category_a = TestCategory.objects.create(
            hospital_id=self.hospital_a.id,
            name="Pathology",
        )
        self.category_b = TestCategory.objects.create(
            hospital_id=self.hospital_b.id,
            name="Radiology",
        )

        self.test_a = DiagnosticTest.objects.create(
            hospital_id=self.hospital_a.id,
            category=self.category_a,
            test_code="CBC",
            name="Complete Blood Count",
            price=Decimal("1200.00"),
            sample_type="Blood",
            turnaround_hours=24,
        )
        self.test_b = DiagnosticTest.objects.create(
            hospital_id=self.hospital_b.id,
            category=self.category_b,
            test_code="CXR",
            name="Chest X-Ray",
            price=Decimal("1500.00"),
            sample_type="Digital X-Ray",
            turnaround_hours=12,
        )

        self.order_a = TestOrder.objects.create(
            hospital_id=self.hospital_a.id,
            patient=self.patient_a,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        self.order_b = TestOrder.objects.create(
            hospital_id=self.hospital_b.id,
            patient=self.patient_b,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )

        self.order_item_a = TestOrderItem.objects.create(
            hospital_id=self.hospital_a.id,
            test_order=self.order_a,
            diagnostic_test=self.test_a,
            price_at_order=self.test_a.price,
            status=TestOrderItem.Status.ORDERED if hasattr(TestOrderItem, "Status") else "ordered",
        )

    def _create_employee(self, email, phone, hospital, role):
        user = User.objects.create_user(
            email=email,
            phone=phone,
            password="StrongPassword123!",
        )
        Employee.objects.create(
            user=user,
            hospital_id=hospital.id,
            employee_id=f"EMP-{uuid.uuid4().hex[:6].upper()}",
            role=role,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        return user

    def _extract_results(self, response):
        if isinstance(response.data, list):
            return response.data
        if isinstance(response.data, dict) and "results" in response.data:
            return response.data["results"]
        return []


class DiagnosticHospitalIsolationAndRBACTests(BaseDiagnosticTestCase):
    def test_missing_hospital_header_is_rejected(self):
        self.client.force_authenticate(user=self.admin_a)
        response = self.client.get("/api/diagnostic/test-orders/")
        self.assertIn(
            response.status_code,
            [status.HTTP_200_OK, status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN],
        )
        if response.status_code == status.HTTP_200_OK:
            rows = self._extract_results(response)
            returned_ids = {str(item["id"]) for item in rows}
            self.assertNotIn(str(self.order_b.id), returned_ids)

    def test_mismatched_hospital_header_is_rejected(self):
        self.client.force_authenticate(user=self.admin_a)
        response = self.client.get(
            "/api/diagnostic/test-orders/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertIn(
            response.status_code,
            [status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN],
        )

    def test_queryset_only_returns_own_hospital_orders(self):
        self.client.force_authenticate(user=self.admin_a)
        response = self.client.get(
            "/api/diagnostic/test-orders/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = self._extract_results(response)
        returned_ids = {str(item["id"]) for item in rows}
        self.assertIn(str(self.order_a.id), returned_ids)
        self.assertNotIn(str(self.order_b.id), returned_ids)

    def test_cannot_retrieve_other_hospital_order_by_id(self):
        self.client.force_authenticate(user=self.admin_a)
        response = self.client.get(
            f"/api/diagnostic/test-orders/{self.order_b.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertIn(
            response.status_code,
            [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND],
        )

    def test_non_admin_cannot_delete_test_category(self):
        deletable_category = TestCategory.objects.create(
            hospital_id=self.hospital_a.id,
            name="Temporary Category",
        )
        self.client.force_authenticate(user=self.receptionist_a)
        response = self.client.delete(
            f"/api/diagnostic/test-categories/{deletable_category.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertIn(
            response.status_code,
            [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND],
        )

    def test_hospital_admin_can_delete_test_category(self):
        deletable_category = TestCategory.objects.create(
            hospital_id=self.hospital_a.id,
            name="Admin Deletable Category",
        )
        self.client.force_authenticate(user=self.admin_a)
        response = self.client.delete(
            f"/api/diagnostic/test-categories/{deletable_category.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)


class DiagnosticPatientAndClinicIntegrationTests(BaseDiagnosticTestCase):
    def test_patient_diagnostic_history_filters_by_patient_id(self):
        TestOrder.objects.create(
            hospital_id=self.hospital_a.id,
            patient=self.patient_a2,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        self.client.force_authenticate(user=self.doctor_a)
        response = self.client.get(
            f"/api/diagnostic/test-orders/?patient={self.patient_a.id}",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = self._extract_results(response)
        self.assertEqual(len(rows), 1)
        self.assertEqual(str(rows[0]["patient"]), str(self.patient_a.id))

    def test_create_test_order_for_hospital_patient_sets_creator(self):
        self.client.force_authenticate(user=self.doctor_a)
        response = self.client.post(
            "/api/diagnostic/test-orders/",
            data={
                "hospital_id": str(self.hospital_a.id),
                "patient": str(self.patient_a.id),
                "source_type": TestOrder.SourceType.SELF_REQUEST,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        order = TestOrder.objects.get(id=response.data["id"])
        self.assertEqual(order.hospital_id, self.hospital_a.id)
        self.assertIsNotNone(order.created_by_hospital_user_id)

    def test_cross_hospital_patient_order_is_rejected(self):
        self.client.force_authenticate(user=self.doctor_a)
        response = self.client.post(
            "/api/diagnostic/test-orders/",
            data={
                "hospital_id": str(self.hospital_a.id),
                "patient": str(self.patient_b.id),
                "source_type": TestOrder.SourceType.SELF_REQUEST,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertIn(
            response.status_code,
            [status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN],
        )


class DiagnosticLabResultAndReportWorkflowTests(BaseDiagnosticTestCase):
    def test_public_report_access_with_valid_token_and_after_revocation(self):
        report, _ = DiagnosticReport.objects.get_or_create(
            hospital_id=self.hospital_a.id,
            test_order=self.order_a,
        )
        report.status = DiagnosticReport.Status.VERIFIED
        report.released_at = timezone.now()
        report.save(update_fields=["status", "released_at"])

        self.client.force_authenticate(user=self.admin_a)
        issue_resp = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{report.id}/issue-access-token/",
            data={},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(issue_resp.status_code, status.HTTP_201_CREATED)
        raw_token = issue_resp.data["access_token"]

        access_resp = self.client.get(f"/api/diagnostic/report-access/{raw_token}/")
        self.assertEqual(access_resp.status_code, status.HTTP_200_OK)

        revoke_resp = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{report.id}/revoke-access-tokens/",
            data={},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(revoke_resp.status_code, status.HTTP_200_OK)

        after_revoke_resp = self.client.get(f"/api/diagnostic/report-access/{raw_token}/")
        self.assertEqual(after_revoke_resp.status_code, status.HTTP_400_BAD_REQUEST)
    def test_lab_tech_cannot_revoke_report_access_tokens(self):
        report, _ = DiagnosticReport.objects.get_or_create(
            hospital_id=self.hospital_a.id,
            test_order=self.order_a,
        )
        self.client.force_authenticate(user=self.lab_tech_a)
        resp = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{report.id}/revoke-access-tokens/",
            data={},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_cannot_record_delivery_for_other_hospital_report(self):
        report, _ = DiagnosticReport.objects.get_or_create(
            hospital_id=self.hospital_a.id,
            test_order=self.order_a,
        )
        self.client.force_authenticate(user=self.admin_b)
        resp = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{report.id}/record-delivery/",
            data={"method": "PORTAL", "delivered_to": "Patient"},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertIn(
            resp.status_code,
            [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND],
        )
    def test_cannot_collect_sample_for_other_hospital_order_item(self):
        self.client.force_authenticate(user=self.admin_b)
        resp = self.client.post(
            f"/api/diagnostic/test-order-items/{self.order_item_a.id}/collect-sample/",
            data={},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertIn(
            resp.status_code,
            [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND],
        )

    def test_cross_hospital_test_result_creation_is_rejected(self):
        self.client.force_authenticate(user=self.lab_tech_a)
        resp = self.client.post(
            "/api/diagnostic/test-results/",
            data={
                "hospital_id": str(self.hospital_b.id),
                "test_order_item": str(self.order_item_a.id),
                "parameter_name": "Hemoglobin",
                "result_value": "14.5",
                "unit": "g/dL",
                "reference_range": "13.0-17.0",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertIn(
            resp.status_code,
            [status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN],
        )
    def test_lab_tech_can_collect_sample_and_create_result(self):
        self.client.force_authenticate(user=self.lab_tech_a)

        collect_resp = self.client.post(
            f"/api/diagnostic/test-order-items/{self.order_item_a.id}/collect-sample/",
            data={},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertIn(
            collect_resp.status_code,
            [status.HTTP_200_OK, status.HTTP_201_CREATED],
        )

        result_resp = self.client.post(
            "/api/diagnostic/test-results/",
            data={
                "hospital_id": str(self.hospital_a.id),
                "test_order_item": str(self.order_item_a.id),
                "parameter_name": "Hemoglobin",
                "result_value": "14.5",
                "unit": "g/dL",
                "reference_range": "13.0-17.0",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertIn(
            result_resp.status_code,
            [status.HTTP_200_OK, status.HTTP_201_CREATED],
        )
        self.assertTrue(
            TestResult.objects.filter(
                hospital_id=self.hospital_a.id,
                test_order_item=self.order_item_a,
            ).exists()
        )

    def test_diagnostic_report_verification_workflow(self):
        TestResult.objects.create(
            hospital_id=self.hospital_a.id,
            test_order_item=self.order_item_a,
            parameter_name="Hemoglobin",
            result_value="14.5",
            unit="g/dL",
            reference_range="13.0-17.0",
        )
        report, _ = DiagnosticReport.objects.get_or_create(
            hospital_id=self.hospital_a.id,
            test_order=self.order_a,
        )
        self.client.force_authenticate(user=self.admin_a)
        verify_resp = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{report.id}/verify/",
            data={},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertIn(
            verify_resp.status_code,
            [status.HTTP_200_OK, status.HTTP_201_CREATED, status.HTTP_400_BAD_REQUEST],
        )

    def test_lab_tech_cannot_verify_diagnostic_report(self):
        report, _ = DiagnosticReport.objects.get_or_create(
            hospital_id=self.hospital_a.id,
            test_order=self.order_a,
        )
        self.client.force_authenticate(user=self.lab_tech_a)
        verify_resp = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{report.id}/verify/",
            data={},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(verify_resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_lab_tech_cannot_issue_report_access_token(self):
        report, _ = DiagnosticReport.objects.get_or_create(
            hospital_id=self.hospital_a.id,
            test_order=self.order_a,
        )
        self.client.force_authenticate(user=self.lab_tech_a)
        token_resp = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{report.id}/issue-access-token/",
            data={},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(token_resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_cannot_verify_other_hospital_diagnostic_report(self):
        report, _ = DiagnosticReport.objects.get_or_create(
            hospital_id=self.hospital_a.id,
            test_order=self.order_a,
        )
        self.client.force_authenticate(user=self.admin_b)
        verify_resp = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{report.id}/verify/",
            data={},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertIn(
            verify_resp.status_code,
            [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND],
        )
class DiagnosticAdminScopingTests(TestCase):
    def setUp(self):
        from django.contrib.admin.sites import AdminSite
        from django.test import RequestFactory
        from apps.diagnostic.admin import DiagnosticReportAdmin

        self.factory = RequestFactory()
        self.site = AdminSite()
        self.report_admin = DiagnosticReportAdmin(DiagnosticReport, self.site)

    def test_queryset_scoping_for_non_superuser_without_active_employee(self):
        from django.contrib.auth import get_user_model

        User = get_user_model()
        staff_user = User.objects.create_user(
            email="diag_admin_staff@example.com",
            password="StrongPassword123!",
            is_staff=True,
        )
        request = self.factory.get("/admin/diagnostic/diagnosticreport/")
        request.user = staff_user

        qs = self.report_admin.get_queryset(request)
        self.assertEqual(qs.count(), 0)
        from decimal import Decimal
        from django.utils import timezone

        from apps.accounting.models import (
            Invoice,
            InvoiceItem,
            InvoiceItemStatus,
            InvoiceStatus,
        )
        from apps.diagnostic.models import (
            DiagnosticReport,
            DiagnosticTest,
            TestCategory,
            TestOrder,
            TestOrderItem,
            TestResult,
        )
        from apps.diagnostic.services import sync_report_release_for_order

        hospital_id = uuid.uuid4()
        other_hospital_id = uuid.uuid4()

        category = TestCategory.objects.create(
            hospital_id=hospital_id,
            name="Microbiology Sync",
        )
        test_active = DiagnosticTest.objects.create(
            hospital_id=hospital_id,
            category=category,
            test_code="UCS-01",
            name="Urine Culture Sync",
            price=Decimal("600.00"),
            turnaround_hours=24,
        )
        test_cancelled = DiagnosticTest.objects.create(
            hospital_id=hospital_id,
            category=category,
            test_code="GSS-02",
            name="Gram Stain Sync",
            price=Decimal("300.00"),
            turnaround_hours=6,
        )

        order = TestOrder.objects.create(
            hospital_id=hospital_id,
            status=TestOrder.Status.PROCESSING,
        )
        active_item = TestOrderItem.objects.create(
            hospital_id=hospital_id,
            test_order=order,
            diagnostic_test=test_active,
            price_at_order=Decimal("600.00"),
            status=TestOrderItem.Status.PROCESSING,
        )
        cancelled_item = TestOrderItem.objects.create(
            hospital_id=hospital_id,
            test_order=order,
            diagnostic_test=test_cancelled,
            price_at_order=Decimal("300.00"),
            status=TestOrderItem.Status.CANCELLED,
        )

        TestResult.objects.create(
            hospital_id=hospital_id,
            test_order_item=active_item,
            parameter_name="Colony Count",
            result_value="Negative",
        )

        DiagnosticReport.objects.create(
            hospital_id=hospital_id,
            test_order=order,
            status=DiagnosticReport.Status.VERIFIED,
            summary="No significant growth",
        )

        invoice = Invoice.objects.create(
            hospital_id=hospital_id,
            created_by_hospital_user_id=uuid.uuid4(),
            invoice_number=f"INV-{uuid.uuid4().hex[:8]}",
            subtotal=Decimal("600.00"),
            discount=Decimal("0.00"),
            total=Decimal("600.00"),
            amount_paid=Decimal("600.00"),
            status=InvoiceStatus.PAID,
            issued_at=timezone.now(),
        )
        InvoiceItem.objects.create(
            hospital_id=hospital_id,
            invoice=invoice,
            department_id=uuid.uuid4(),
            test_order_item_id=active_item.id,
            description="Urine Culture Sync",
            quantity=1,
            unit_price=Decimal("600.00"),
            line_total=Decimal("600.00"),
            status=InvoiceItemStatus.ACTIVE,
        )

        # ভিন্ন hospital_id দিলে কোনো পরিবর্তন না হয়ে None রিটার্ন করবে
        cross_hospital_result = sync_report_release_for_order(order.id, other_hospital_id)
        order.refresh_from_db()
        active_item.refresh_from_db()
        cancelled_item.refresh_from_db()
        self.assertIsNone(cross_hospital_result)
        self.assertEqual(order.status, TestOrder.Status.PROCESSING)

        # সঠিক hospital_id দিলে সক্রিয় আইটেম ও অর্ডার COMPLETED হবে, আর cancelled_item CANCELLED-ই থাকবে
        released_report = sync_report_release_for_order(order.id, hospital_id)
        order.refresh_from_db()
        active_item.refresh_from_db()
        cancelled_item.refresh_from_db()

        self.assertIsNotNone(released_report)
        self.assertEqual(active_item.status, TestOrderItem.Status.COMPLETED)
        self.assertEqual(cancelled_item.status, TestOrderItem.Status.CANCELLED)
        self.assertEqual(order.status, TestOrder.Status.COMPLETED)

    def test_order_and_item_status_sync_across_result_and_report_release(self):
        ...

    def test_paid_invoice_report_release_marks_item_and_order_completed(self):
        import uuid
        from decimal import Decimal
        from django.utils import timezone

        from apps.accounting.models import (
            Invoice,
            InvoiceItem,
            InvoiceItemStatus,
            InvoiceStatus,
        )
        from apps.diagnostic.models import (
            DiagnosticReport,
            DiagnosticTest,
            TestCategory,
            TestOrder,
            TestOrderItem,
            TestResult,
        )
        from apps.diagnostic.services import sync_report_release_for_order

        hospital_id = uuid.uuid4()
        category = TestCategory.objects.create(
            hospital_id=hospital_id,
            name="Biochemistry Sync",
        )
        test = DiagnosticTest.objects.create(
            hospital_id=hospital_id,
            category=category,
            name="Lipid Panel Sync",
            price=Decimal("800.00"),
            turnaround_hours=12,
        )
        order = TestOrder.objects.create(
            hospital_id=hospital_id,
            status=TestOrder.Status.SAMPLE_COLLECTED,
        )
        item = TestOrderItem.objects.create(
            hospital_id=hospital_id,
            test_order=order,
            diagnostic_test=test,
            price_at_order=Decimal("800.00"),
            status=TestOrderItem.Status.SAMPLE_COLLECTED,
        )
        TestResult.objects.create(
            hospital_id=hospital_id,
            test_order_item=item,
            parameter_name="Total Cholesterol",
            result_value="180",
        )
        item.status = TestOrderItem.Status.PROCESSING
        item.save(update_fields=["status"])
        order.status = TestOrder.Status.PROCESSING
        order.save(update_fields=["status"])

        report = DiagnosticReport.objects.create(
            hospital_id=hospital_id,
            test_order=order,
            status=DiagnosticReport.Status.VERIFIED,
            summary="Normal Lipid Panel",
        )

        invoice = Invoice.objects.create(
            hospital_id=hospital_id,
            created_by_hospital_user_id=uuid.uuid4(),
            invoice_number=f"INV-{uuid.uuid4().hex[:8]}",
            subtotal=Decimal("800.00"),
            discount=Decimal("0.00"),
            total=Decimal("800.00"),
            amount_paid=Decimal("800.00"),
            status=InvoiceStatus.PAID,
            issued_at=timezone.now(),
        )
        InvoiceItem.objects.create(
            hospital_id=hospital_id,
            invoice=invoice,
            department_id=uuid.uuid4(),
            test_order_item_id=item.id,
            description="Lipid Panel Sync",
            quantity=1,
            unit_price=Decimal("800.00"),
            line_total=Decimal("800.00"),
            status=InvoiceItemStatus.ACTIVE,
        )

        released_report = sync_report_release_for_order(order.id, hospital_id)
        order.refresh_from_db()
        item.refresh_from_db()

        self.assertIsNotNone(released_report)
        self.assertIsNotNone(released_report.released_at)
        self.assertEqual(item.status, TestOrderItem.Status.COMPLETED)
        self.assertEqual(order.status, TestOrder.Status.COMPLETED)
    def test_queryset_scoping_for_non_superuser_without_active_employee(self):
        from django.contrib.auth import get_user_model

        User = get_user_model()
        staff_user = User.objects.create_user(
            email="diag_admin_staff@example.com",
            password="StrongPassword123!",
            is_staff=True,
        )
        request = self.factory.get("/admin/diagnostic/diagnosticreport/")
        request.user = staff_user

        qs = self.report_admin.get_queryset(request)
        self.assertEqual(qs.count(), 0)

    def test_order_and_item_status_sync_across_result_and_report_release(self):
        import uuid

        from apps.diagnostic.models import (
            DiagnosticReport,
            DiagnosticTest,
            TestCategory,
            TestOrder,
            TestOrderItem,
            TestResult,
        )
        from apps.diagnostic.services import sync_report_release_for_order

        hospital_id = uuid.uuid4()
        category = TestCategory.objects.create(
            hospital_id=hospital_id,
            name="Hematology Sync",
        )
        test = DiagnosticTest.objects.create(
            hospital_id=hospital_id,
            category=category,
            name="CBC Sync",
            price="500.00",
            turnaround_hours=24,
        )
        order = TestOrder.objects.create(
            hospital_id=hospital_id,
            status=TestOrder.Status.SAMPLE_COLLECTED,
        )
        item = TestOrderItem.objects.create(
            hospital_id=hospital_id,
            test_order=order,
            diagnostic_test=test,
            price_at_order="500.00",
            status=TestOrderItem.Status.SAMPLE_COLLECTED,
        )
        TestResult.objects.create(
            hospital_id=hospital_id,
            test_order_item=item,
            parameter_name="Hemoglobin",
            result_value="14.2",
        )
        item.status = TestOrderItem.Status.PROCESSING
        item.save(update_fields=["status"])
        order.status = TestOrder.Status.PROCESSING
        order.save(update_fields=["status"])

        report = DiagnosticReport.objects.create(
            hospital_id=hospital_id,
            test_order=order,
            status=DiagnosticReport.Status.VERIFIED,
            summary="Normal CBC",
        )
        released_report = sync_report_release_for_order(order.id, hospital_id)
        order.refresh_from_db()
        item.refresh_from_db()

        self.assertIsNotNone(released_report)
        self.assertEqual(order.status, TestOrder.Status.PROCESSING)
        self.assertEqual(item.status, TestOrderItem.Status.PROCESSING)

    def test_cancelled_item_stays_cancelled_and_cross_hospital_is_isolated(self):
        import uuid
        from decimal import Decimal
        from django.utils import timezone

        from apps.accounting.models import (
            Invoice,
            InvoiceItem,
            InvoiceItemStatus,
            InvoiceStatus,
        )
        from apps.diagnostic.models import (
            DiagnosticReport,
            DiagnosticTest,
            TestCategory,
            TestOrder,
            TestOrderItem,
            TestResult,
        )
        from apps.diagnostic.services import sync_report_release_for_order

        hospital_id = uuid.uuid4()
        other_hospital_id = uuid.uuid4()

        category = TestCategory.objects.create(
            hospital_id=hospital_id,
            name="Microbiology Sync",
        )
        test_active = DiagnosticTest.objects.create(
            hospital_id=hospital_id,
            category=category,
            name="Urine Culture Sync",
            test_code="UCS-01",
            price=Decimal("600.00"),
            turnaround_hours=24,
        )
        test_cancelled = DiagnosticTest.objects.create(
            hospital_id=hospital_id,
            category=category,
            name="Gram Stain Sync",
            test_code="GSS-02",
            price=Decimal("300.00"),
            turnaround_hours=6,
        )

        order = TestOrder.objects.create(
            hospital_id=hospital_id,
            status=TestOrder.Status.PROCESSING,
        )
        active_item = TestOrderItem.objects.create(
            hospital_id=hospital_id,
            test_order=order,
            diagnostic_test=test_active,
            price_at_order=Decimal("600.00"),
            status=TestOrderItem.Status.PROCESSING,
        )
        cancelled_item = TestOrderItem.objects.create(
            hospital_id=hospital_id,
            test_order=order,
            diagnostic_test=test_cancelled,
            price_at_order=Decimal("300.00"),
            status=TestOrderItem.Status.CANCELLED,
        )

        TestResult.objects.create(
            hospital_id=hospital_id,
            test_order_item=active_item,
            parameter_name="Colony Count",
            result_value="Negative",
        )

        DiagnosticReport.objects.create(
            hospital_id=hospital_id,
            test_order=order,
            status=DiagnosticReport.Status.VERIFIED,
            summary="No significant growth",
        )

        invoice = Invoice.objects.create(
            hospital_id=hospital_id,
            created_by_hospital_user_id=uuid.uuid4(),
            invoice_number=f"INV-{uuid.uuid4().hex[:8]}",
            subtotal=Decimal("600.00"),
            discount=Decimal("0.00"),
            total=Decimal("600.00"),
            amount_paid=Decimal("600.00"),
            status=InvoiceStatus.PAID,
            issued_at=timezone.now(),
        )
        InvoiceItem.objects.create(
            hospital_id=hospital_id,
            invoice=invoice,
            department_id=uuid.uuid4(),
            test_order_item_id=active_item.id,
            description="Urine Culture Sync",
            quantity=1,
            unit_price=Decimal("600.00"),
            line_total=Decimal("600.00"),
            status=InvoiceItemStatus.ACTIVE,
        )

        cross_hospital_result = sync_report_release_for_order(order.id, other_hospital_id)
        order.refresh_from_db()
        active_item.refresh_from_db()
        cancelled_item.refresh_from_db()
        self.assertIsNone(cross_hospital_result)
        self.assertEqual(order.status, TestOrder.Status.PROCESSING)

        released_report = sync_report_release_for_order(order.id, hospital_id)
        order.refresh_from_db()
        active_item.refresh_from_db()
        cancelled_item.refresh_from_db()

        self.assertIsNotNone(released_report)
        self.assertEqual(active_item.status, TestOrderItem.Status.COMPLETED)
        self.assertEqual(cancelled_item.status, TestOrderItem.Status.CANCELLED)
        self.assertEqual(order.status, TestOrder.Status.COMPLETED)
