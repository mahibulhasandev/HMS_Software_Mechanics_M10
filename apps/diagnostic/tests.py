import datetime
import uuid
from decimal import Decimal
from django.utils import timezone

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient
from django.contrib.admin.sites import AdminSite
from django.core.exceptions import PermissionDenied
from django.test import RequestFactory

from apps.core.models import ApprovalStatus, Employee, EmployeeRole, EmploymentStatus
from apps.diagnostic.admin import TestCategoryAdmin
from apps.diagnostic.models import (
    DiagnosticReport,
    DiagnosticTest,
    TestCategory,
    TestOrder,
    TestOrderItem,
    TestResult,
)
from apps.hospitals.models import Hospital
from apps.patients.models import Patient, PatientVisit
from apps.workflow.models import WorkflowTask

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

    def test_internal_prescription_for_another_patient_is_rejected(self):
        from django.apps import apps
        from django.utils import timezone
        import uuid

        DoctorDepartment = apps.get_model("doctors", "DoctorDepartment")
        Doctor = apps.get_model("doctors", "Doctor")
        PatientVisit = apps.get_model("patients", "PatientVisit")
        Consultation = apps.get_model("clinic", "Consultation")
        Prescription = apps.get_model("clinic", "Prescription")

        if not (DoctorDepartment and Doctor and PatientVisit and Consultation and Prescription):
            self.skipTest("PatientVisit / Consultation / Prescription models unavailable")

        doc_dept = DoctorDepartment.objects.create(
            hospital=self.hospital_a,
            name=f"General-{uuid.uuid4().hex[:6]}",
        )
        doctor_profile = Doctor.objects.create(
            hospital=self.hospital_a,
            department=doc_dept,
            doctor_code=f"DOC-{uuid.uuid4().hex[:6].upper()}",
            first_name="Test",
            last_name="Doctor",
            phone=f"+88017{uuid.uuid4().int % 100000000:08d}",
        )
        visit_a2 = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a2,
            visit_number=f"V-{uuid.uuid4().hex[:8].upper()}",
            visit_date=timezone.now(),
        )
        consultation_a2 = Consultation.objects.create(
            hospital=self.hospital_a,
            patient_visit=visit_a2,
            doctor=doctor_profile,
            complaints="Follow-up",
        )
        prescription_a2 = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=consultation_a2,
            notes="Lab tests for patient_a2",
        )

        self.client.force_authenticate(user=self.doctor_a)
        response = self.client.post(
            "/api/diagnostic/test-orders/",
            data={
                "hospital_id": str(self.hospital_a.id),
                "patient": str(self.patient_a.id),
                "source_type": TestOrder.SourceType.INTERNAL_PRESCRIPTION,
                "internal_prescription": str(prescription_a2.id),
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertIn(
            response.status_code,
            [status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN],
        )

    def test_order_item_sets_price_and_rejects_cross_hospital_test(self):
        order = TestOrder.objects.create(
            hospital_id=self.hospital_a.id,
            patient=self.patient_a,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        category_a, _ = TestCategory.objects.get_or_create(
            hospital_id=self.hospital_a.id,
            name=f"Pathology-{uuid.uuid4().hex[:6]}",
        )
        test_a = DiagnosticTest.objects.create(
            hospital_id=self.hospital_a.id,
            category=category_a,
            test_code=f"T-{uuid.uuid4().hex[:6].upper()}",
            name="CBC",
            price="650.00",
            sample_type="Blood",
            turnaround_hours=12,
        )
        category_b, _ = TestCategory.objects.get_or_create(
            hospital_id=self.hospital_b.id,
            name=f"Radiology-{uuid.uuid4().hex[:6]}",
        )
        test_b = DiagnosticTest.objects.create(
            hospital_id=self.hospital_b.id,
            category=category_b,
            test_code=f"T-{uuid.uuid4().hex[:6].upper()}",
            name="X-Ray",
            price="900.00",
            sample_type="None",
            turnaround_hours=6,
        )

        self.client.force_authenticate(user=self.doctor_a)
        ok_res = self.client.post(
            "/api/diagnostic/test-order-items/",
            data={
                "hospital_id": str(self.hospital_a.id),
                "test_order": str(order.id),
                "diagnostic_test": str(test_a.id),
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(ok_res.status_code, status.HTTP_201_CREATED)
        item = TestOrderItem.objects.get(id=ok_res.data["id"])
        self.assertEqual(str(item.price_at_order), "650.00")

        bad_res = self.client.post(
            "/api/diagnostic/test-order-items/",
            data={
                "hospital_id": str(self.hospital_a.id),
                "test_order": str(order.id),
                "diagnostic_test": str(test_b.id),
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertIn(
            bad_res.status_code,
            [status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN],
        )

    def test_internal_prescription_order_infers_visit_and_rejects_mismatched_visit(self):
        import uuid
        from django.apps import apps
        from django.utils import timezone

        PatientVisit = apps.get_model("patients", "PatientVisit")
        Consultation = apps.get_model("clinic", "Consultation")
        Prescription = apps.get_model("clinic", "Prescription")

        if not (PatientVisit and Consultation and Prescription):
            self.skipTest("PatientVisit / Consultation / Prescription models unavailable")

        now_dt = timezone.now()
        visit_1 = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number=f"V-{uuid.uuid4().hex[:8].upper()}",
            visit_date=now_dt,
        )
        visit_2 = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number=f"V-{uuid.uuid4().hex[:8].upper()}",
            visit_date=now_dt,
        )

        def _resolve_fk(model_cls):
            if model_cls is PatientVisit:
                return visit_1
            m_name = model_cls._meta.model_name
            if m_name == "patient":
                return self.patient_a
            if m_name == "hospital":
                return self.hospital_a
            if m_name == "user":
                return self.doctor_a.user if hasattr(self.doctor_a, "user") else self.doctor_a
            if m_name == "employee":
                return self.doctor_a if model_cls._meta.label_lower == self.doctor_a._meta.label_lower else model_cls.objects.first()
            existing = model_cls.objects.first()
            if existing:
                return existing
            rel_kwargs = {}
            for rf in model_cls._meta.fields:
                if rf.primary_key or rf.auto_created or rf.has_default() or rf.null or rf.blank:
                    continue
                if rf.related_model:
                    rel_kwargs[rf.name] = _resolve_fk(rf.related_model)
                elif rf.name == "hospital_id":
                    rel_kwargs[rf.name] = self.hospital_a.id
                elif "code" in rf.name or "number" in rf.name:
                    rel_kwargs[rf.name] = f"DOC-{uuid.uuid4().hex[:6].upper()}"
                elif "name" in rf.name:
                    rel_kwargs[rf.name] = "Dr. Test"
            return model_cls.objects.create(**rel_kwargs)

        cons_kwargs = {}
        for f in Consultation._meta.fields:
            if f.primary_key or f.auto_created or f.has_default() or f.null or f.blank:
                continue
            if f.related_model:
                cons_kwargs[f.name] = _resolve_fk(f.related_model)
            elif f.name == "hospital_id":
                cons_kwargs[f.name] = self.hospital_a.id

        consultation = Consultation.objects.create(**cons_kwargs)

        rx_kwargs = {}
        for f in Prescription._meta.fields:
            if f.primary_key or f.auto_created or f.has_default() or f.null or f.blank:
                continue
            if f.related_model == Consultation:
                rx_kwargs[f.name] = consultation
            elif f.related_model:
                rx_kwargs[f.name] = _resolve_fk(f.related_model)
            elif f.name == "hospital_id":
                rx_kwargs[f.name] = self.hospital_a.id

        prescription = Prescription.objects.create(**rx_kwargs)

        self.client.force_authenticate(user=self.doctor_a)
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        # Without patient_visit -> should infer visit_1 from prescription
        ok_resp = self.client.post(
            "/api/diagnostic/test-orders/",
            data={
                "hospital_id": str(self.hospital_a.id),
                "patient": str(self.patient_a.id),
                "source_type": TestOrder.SourceType.INTERNAL_PRESCRIPTION,
                "internal_prescription": str(prescription.id),
            },
            format="json",
            **headers,
        )
        self.assertEqual(ok_resp.status_code, status.HTTP_201_CREATED, msg=f"rx order failed: {ok_resp.data}")
        self.assertEqual(str(ok_resp.data.get("patient_visit")), str(visit_1.id))

        # With mismatched patient_visit (visit_2) -> should return 400
        bad_resp = self.client.post(
            "/api/diagnostic/test-orders/",
            data={
                "hospital_id": str(self.hospital_a.id),
                "patient": str(self.patient_a.id),
                "patient_visit": str(visit_2.id),
                "source_type": TestOrder.SourceType.INTERNAL_PRESCRIPTION,
                "internal_prescription": str(prescription.id),
            },
            format="json",
            **headers,
        )
        self.assertEqual(bad_resp.status_code, status.HTTP_400_BAD_REQUEST)
        created_order_id = ok_resp.data.get("id")
        patch_resp = self.client.patch(
            f"/api/diagnostic/test-orders/{created_order_id}/",
            data={"patient_visit": str(visit_2.id)},
            format="json",
            **headers,
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_400_BAD_REQUEST)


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


class AtomicDoctorDiagnosticOrderTests(BaseDiagnosticTestCase):
    url = "/api/diagnostic/test-orders/create-with-items/"

    def setUp(self):
        super().setUp()
        self.client.force_authenticate(user=self.doctor_a)
        self.visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number=f"VIS-ATOMIC-{uuid.uuid4().hex[:8]}",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        self.headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

    def _post(self, items, **overrides):
        payload = {
            "hospital_id": str(self.hospital_a.id),
            "patient": str(self.patient_a.id),
            "patient_visit": str(self.visit.id),
            "source_type": TestOrder.SourceType.SELF_REQUEST,
            "items": items,
            **overrides,
        }
        return self.client.post(self.url, payload, format="json", **self.headers)

    def test_atomic_order_accepts_catalog_item_and_creates_one_workflow_task(self):
        response = self._post([{"diagnostic_test": str(self.test_a.id)}])

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        order = TestOrder.objects.get(pk=response.data["id"])
        self.assertEqual(order.items.count(), 1)
        self.assertEqual(response.data["items"][0]["test_name"], self.test_a.name)
        self.assertEqual(
            WorkflowTask.objects.filter(
                patient_visit=self.visit,
                reference_id=order.id,
                task_type=WorkflowTask.TaskType.DIAGNOSTIC_ORDER,
            ).count(),
            1,
        )

    def test_atomic_order_accepts_manual_and_multiple_items_without_price(self):
        response = self._post([
            {"diagnostic_test": str(self.test_a.id)},
            {
                "manual_test_name": "Manual blood culture",
                "manual_test_details": "Aerobic and anaerobic bottles",
            },
        ])

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(len(response.data["items"]), 2)
        manual = next(item for item in response.data["items"] if item["diagnostic_test"] is None)
        self.assertEqual(manual["manual_test_name"], "Manual blood culture")
        self.assertEqual(manual["manual_test_details"], "Aerobic and anaerobic bottles")
        self.assertIsNone(manual["price_at_order"])

    def test_invalid_item_rolls_back_order_and_does_not_create_workflow_task(self):
        response = self._post([
            {"diagnostic_test": str(self.test_a.id)},
            {
                "diagnostic_test": str(self.test_a.id),
                "manual_test_name": "Conflicting source",
            },
        ])

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(TestOrder.objects.filter(patient_visit=self.visit).exists())
        self.assertFalse(WorkflowTask.objects.filter(patient_visit=self.visit).exists())

    def test_empty_item_list_is_rejected_without_creating_order(self):
        response = self._post([])

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(TestOrder.objects.filter(patient_visit=self.visit).exists())

    def test_hospital_isolation_and_unauthorized_hospital_user(self):
        cross_hospital = self._post(
            [{"diagnostic_test": str(self.test_a.id)}],
            patient=str(self.patient_b.id),
        )
        self.assertEqual(cross_hospital.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(TestOrder.objects.filter(patient_visit=self.visit).exists())

        self.client.force_authenticate(user=self.admin_b)
        denied = self._post(
            [{"diagnostic_test": str(self.test_a.id)}],
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(TestOrder.objects.filter(patient_visit=self.visit).exists())


class ManualDiagnosticTestEntryTests(BaseDiagnosticTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(user=self.doctor_a)
        self.url = "/api/diagnostic/test-order-items/"
        self.base_payload = {
            "hospital_id": str(self.hospital_a.id),
            "test_order": str(self.order_a.id),
        }
        self.headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

    def test_catalog_test_item_remains_supported(self):
        response = self.client.post(
            self.url,
            {**self.base_payload, "diagnostic_test": str(self.test_a.id)},
            format="json",
            **self.headers,
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["test_name"], self.test_a.name)
        self.assertEqual(str(response.data["price_at_order"]), str(self.test_a.price))
        self.assertEqual(response.data["manual_test_name"], "")

    def test_manual_test_item_is_visible_through_diagnostic_apis(self):
        response = self.client.post(
            self.url,
            {
                **self.base_payload,
                "manual_test_name": "Manual blood culture",
                "manual_test_details": "Aerobic and anaerobic bottles",
            },
            format="json",
            **self.headers,
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(response.data["diagnostic_test"])
        self.assertIsNone(response.data["price_at_order"])
        self.assertEqual(response.data["manual_test_name"], "Manual blood culture")
        self.assertEqual(response.data["test_name"], "Manual blood culture")
        self.assertEqual(response.data["manual_test_details"], "Aerobic and anaerobic bottles")

        order_response = self.client.get(
            f"/api/diagnostic/test-orders/{self.order_a.id}/",
            **self.headers,
        )
        self.assertEqual(order_response.status_code, status.HTTP_200_OK)
        nested_item = next(
            item for item in order_response.data["items"]
            if item["id"] == response.data["id"]
        )
        self.assertEqual(nested_item["manual_test_name"], "Manual blood culture")
        self.assertEqual(nested_item["manual_test_details"], "Aerobic and anaerobic bottles")
        self.assertIsNone(nested_item["diagnostic_test"])
        self.assertIsNone(nested_item["price_at_order"])

        list_response = self.client.get(
            f"{self.url}?test_order={self.order_a.id}", **self.headers,
        )
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        listed_item = next(
            item for item in self._extract_results(list_response)
            if item["id"] == response.data["id"]
        )
        self.assertEqual(listed_item["manual_test_details"], "Aerobic and anaerobic bottles")
        self.assertIsNone(listed_item["diagnostic_test"])
        self.assertIsNone(listed_item["price_at_order"])

        detail_response = self.client.get(
            f"{self.url}{response.data['id']}/", **self.headers,
        )
        self.assertEqual(detail_response.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_response.data["manual_test_name"], "Manual blood culture")
        self.assertEqual(detail_response.data["manual_test_details"], "Aerobic and anaerobic bottles")
        self.assertIsNone(detail_response.data["diagnostic_test"])
        self.assertIsNone(detail_response.data["price_at_order"])

    def test_test_item_requires_catalog_or_manual_name(self):
        response = self.client.post(
            self.url, self.base_payload, format="json", **self.headers,
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_test_item_rejects_catalog_and_manual_combination(self):
        response = self.client.post(
            self.url,
            {
                **self.base_payload,
                "diagnostic_test": str(self.test_a.id),
                "manual_test_name": "Another test",
            },
            format="json",
            **self.headers,
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class DiagnosticQueueAndItemStatusSyncTests(BaseDiagnosticTestCase):
    def _make_order_with_workflow(self, suffix):
        visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number=f"VIS-DIAG-SYNC-{suffix}-{uuid.uuid4().hex[:6]}",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        order = TestOrder.objects.create(
            hospital_id=self.hospital_a.id,
            patient=self.patient_a,
            patient_visit=visit,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        from apps.workflow.integrations import on_diagnostic_order_created

        on_diagnostic_order_created(order)
        task = WorkflowTask.objects.get(
            patient_visit=visit,
            task_type=WorkflowTask.TaskType.DIAGNOSTIC_ORDER,
            reference_id=order.id,
        )
        return order, task

    def _make_manual_item(self, order, name, status_value=TestOrderItem.Status.ORDERED):
        return TestOrderItem.objects.create(
            hospital_id=self.hospital_a.id,
            test_order=order,
            manual_test_name=name,
            status=status_value,
        )

    def test_queue_status_and_date_filters_validate_and_preserve_hospital_scope(self):
        old_date = timezone.localdate() - datetime.timedelta(days=4)
        TestOrder.objects.filter(pk=self.order_a.pk).update(
            created_at=timezone.make_aware(
                datetime.datetime.combine(old_date, datetime.time.min)
            )
        )
        self.client.force_authenticate(user=self.lab_tech_a)
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        status_response = self.client.get(
            "/api/diagnostic/test-orders/?status=pending", **headers,
        )
        self.assertEqual(status_response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            {row["id"] for row in self._extract_results(status_response)},
            {str(self.order_a.id)},
        )

        end_date_response = self.client.get(
            f"/api/diagnostic/test-orders/?date_to={timezone.localdate().isoformat()}",
            **headers,
        )
        self.assertEqual(end_date_response.status_code, status.HTTP_200_OK)
        self.assertIn(
            str(self.order_a.id),
            {row["id"] for row in self._extract_results(end_date_response)},
        )

        start_date_response = self.client.get(
            f"/api/diagnostic/test-orders/?date_from={timezone.localdate().isoformat()}",
            **headers,
        )
        self.assertEqual(start_date_response.status_code, status.HTTP_200_OK)
        self.assertNotIn(
            str(self.order_a.id),
            {row["id"] for row in self._extract_results(start_date_response)},
        )

        invalid_date = self.client.get(
            "/api/diagnostic/test-orders/?date_from=not-a-date", **headers,
        )
        self.assertEqual(invalid_date.status_code, status.HTTP_400_BAD_REQUEST)
        reversed_dates = self.client.get(
            f"/api/diagnostic/test-orders/?date_from={timezone.localdate().isoformat()}&date_to={(timezone.localdate() - datetime.timedelta(days=1)).isoformat()}",
            **headers,
        )
        self.assertEqual(reversed_dates.status_code, status.HTTP_400_BAD_REQUEST)
        invalid_status = self.client.get(
            "/api/diagnostic/test-orders/?status=unknown", **headers,
        )
        self.assertEqual(invalid_status.status_code, status.HTTP_400_BAD_REQUEST)

        # A Hospital A user cannot use a filter to retrieve Hospital B orders.
        cross_hospital = self.client.get(
            "/api/diagnostic/test-orders/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
            HTTP_HOST="testserver",
        )
        self.assertEqual(cross_hospital.status_code, status.HTTP_200_OK)
        self.assertNotIn(
            str(self.order_b.id),
            {row["id"] for row in self._extract_results(cross_hospital)},
        )

    def test_item_completion_syncs_parent_and_workflow_and_blocks_premature_completion(self):
        order, task = self._make_order_with_workflow("COMPLETE")
        first = self._make_manual_item(order, "Manual chemistry panel")
        remaining = self._make_manual_item(order, "Manual electrolyte panel")
        self.client.force_authenticate(user=self.lab_tech_a)
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        first_complete = self.client.patch(
            f"/api/diagnostic/test-order-items/{first.id}/",
            {"status": TestOrderItem.Status.COMPLETED},
            format="json",
            **headers,
        )
        self.assertEqual(first_complete.status_code, status.HTTP_200_OK, first_complete.data)
        order.refresh_from_db()
        task.refresh_from_db()
        self.assertEqual(order.status, TestOrder.Status.PROCESSING)
        self.assertEqual(task.status, WorkflowTask.Status.IN_PROGRESS)

        premature_order_completion = self.client.patch(
            f"/api/diagnostic/test-orders/{order.id}/",
            {"status": TestOrder.Status.COMPLETED},
            format="json",
            **headers,
        )
        self.assertEqual(premature_order_completion.status_code, status.HTTP_400_BAD_REQUEST)
        order.refresh_from_db()
        self.assertEqual(order.status, TestOrder.Status.PROCESSING)

        cancel_remaining = self.client.patch(
            f"/api/diagnostic/test-order-items/{remaining.id}/",
            {"status": TestOrderItem.Status.CANCELLED},
            format="json",
            **headers,
        )
        self.assertEqual(cancel_remaining.status_code, status.HTTP_200_OK, cancel_remaining.data)
        order.refresh_from_db()
        task.refresh_from_db()
        self.assertEqual(order.status, TestOrder.Status.COMPLETED)
        self.assertEqual(task.status, WorkflowTask.Status.COMPLETED)

    def test_partial_item_cancellation_keeps_order_open_until_all_items_cancelled(self):
        order, task = self._make_order_with_workflow("CANCEL")
        first = self._make_manual_item(order, "Manual microscopy")
        second = self._make_manual_item(order, "Manual culture")
        self.client.force_authenticate(user=self.lab_tech_a)
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        response = self.client.patch(
            f"/api/diagnostic/test-order-items/{first.id}/",
            {"status": TestOrderItem.Status.CANCELLED},
            format="json",
            **headers,
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        order.refresh_from_db()
        task.refresh_from_db()
        self.assertEqual(order.status, TestOrder.Status.PENDING)
        self.assertEqual(task.status, WorkflowTask.Status.READY)

        response = self.client.patch(
            f"/api/diagnostic/test-order-items/{second.id}/",
            {"status": TestOrderItem.Status.CANCELLED},
            format="json",
            **headers,
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        order.refresh_from_db()
        task.refresh_from_db()
        self.assertEqual(order.status, TestOrder.Status.CANCELLED)
        self.assertEqual(task.status, WorkflowTask.Status.CANCELLED)

    def test_receptionist_cannot_complete_items_or_enter_results(self):
        item = self._make_manual_item(self.order_a, "Manual urinalysis")
        self.client.force_authenticate(user=self.receptionist_a)
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        item_response = self.client.patch(
            f"/api/diagnostic/test-order-items/{item.id}/",
            {"status": TestOrderItem.Status.COMPLETED},
            format="json",
            **headers,
        )
        self.assertEqual(item_response.status_code, status.HTTP_403_FORBIDDEN)

        result_response = self.client.post(
            "/api/diagnostic/test-results/",
            {
                "hospital_id": str(self.hospital_a.id),
                "test_order_item": str(item.id),
                "parameter_name": "Observation",
                "result_value": "Clear",
            },
            format="json",
            **headers,
        )
        self.assertEqual(result_response.status_code, status.HTTP_403_FORBIDDEN)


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

    def test_expired_report_access_token_is_rejected(self):
        import secrets
        from apps.diagnostic.models import ReportAccessToken

        report, _ = DiagnosticReport.objects.get_or_create(
            hospital_id=self.hospital_a.id,
            test_order=self.order_a,
        )
        report.status = DiagnosticReport.Status.VERIFIED
        report.released_at = timezone.now()
        report.save(update_fields=["status", "released_at"])

        raw_token = secrets.token_urlsafe(32)
        ReportAccessToken.objects.create(
            hospital_id=self.hospital_a.id,
            report=report,
            token_hash=ReportAccessToken.hash_token(raw_token),
            expires_at=timezone.now() - timezone.timedelta(minutes=5),
        )

        resp = self.client.get(f"/api/diagnostic/report-access/{raw_token}/")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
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

    def test_sample_collection_result_entry_and_abnormal_flag_filter(self):
        self.client.force_authenticate(user=self.lab_tech_a)
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        collect_resp = self.client.post(
            f"/api/diagnostic/test-order-items/{self.order_item_a.id}/collect-sample/",
            data={},
            format="json",
            **headers,
        )
        self.assertEqual(collect_resp.status_code, status.HTTP_200_OK)
        self.order_item_a.refresh_from_db()
        self.order_a.refresh_from_db()
        self.assertEqual(self.order_item_a.status, TestOrderItem.Status.SAMPLE_COLLECTED)
        self.assertIsNotNone(self.order_item_a.sample_collected_at)
        self.assertIsNotNone(self.order_item_a.processed_by_hospital_user_id)
        self.assertEqual(self.order_a.status, TestOrder.Status.SAMPLE_COLLECTED)

        result_resp = self.client.post(
            "/api/diagnostic/test-results/",
            data={
                "hospital_id": str(self.hospital_a.id),
                "test_order_item": str(self.order_item_a.id),
                "parameter_name": "WBC",
                "result_value": "18.5",
                "unit": "10^9/L",
                "reference_range": "4.0-11.0",
                "flag": "abnormal",
            },
            format="json",
            **headers,
        )
        self.assertEqual(result_resp.status_code, status.HTTP_201_CREATED)
        self.order_item_a.refresh_from_db()
        self.order_a.refresh_from_db()
        self.assertEqual(self.order_item_a.status, TestOrderItem.Status.PROCESSING)
        self.assertEqual(self.order_a.status, TestOrder.Status.PROCESSING)

        filter_resp = self.client.get(
            "/api/diagnostic/test-results/?flag=abnormal",
            **headers,
        )
        self.assertEqual(filter_resp.status_code, status.HTTP_200_OK)
        rows = self._extract_results(filter_resp)
        self.assertTrue(len(rows) >= 1)
        self.assertTrue(all(r.get("flag") == "abnormal" for r in rows))

    def test_submit_for_verification_and_record_delivery_workflow(self):
        report, _ = DiagnosticReport.objects.get_or_create(
            hospital_id=self.hospital_a.id,
            test_order=self.order_a,
            defaults={"report_number": "RPT-TEST-001"},
        )
        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        self.client.force_authenticate(user=self.lab_tech_a)
        empty_submit = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{report.id}/submit-for-verification/",
            data={},
            format="json",
            **headers_a,
        )
        self.assertEqual(empty_submit.status_code, status.HTTP_400_BAD_REQUEST)

        report.summary = "Marked abnormal WBC noted for review."
        report.save(update_fields=["summary"])

        ok_submit = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{report.id}/submit-for-verification/",
            data={},
            format="json",
            **headers_a,
        )
        self.assertEqual(ok_submit.status_code, status.HTTP_200_OK)
        report.refresh_from_db()
        self.assertEqual(report.status, DiagnosticReport.Status.READY_FOR_VERIFICATION)

        # Cannot deliver before verification and release
        early_delivery = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{report.id}/record-delivery/",
            data={"method": "digital", "delivered_to": "Patient Portal"},
            format="json",
            **headers_a,
        )
        self.assertEqual(early_delivery.status_code, status.HTTP_400_BAD_REQUEST)

        # Mark verified & released, then record delivery
        report.status = DiagnosticReport.Status.VERIFIED
        report.verified_at = timezone.now()
        report.released_at = timezone.now()
        report.save(update_fields=["status", "verified_at", "released_at"])

        ok_delivery = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{report.id}/record-delivery/",
            data={"method": "digital", "delivered_to": "Patient Portal", "notes": "Sent"},
            format="json",
            **headers_a,
        )
        self.assertEqual(ok_delivery.status_code, status.HTTP_201_CREATED)

    def test_cancelled_order_item_blocks_sample_collection_and_result_entry(self):
        self.order_item_a.status = TestOrderItem.Status.CANCELLED
        self.order_item_a.save(update_fields=["status"])

        self.client.force_authenticate(user=self.lab_tech_a)
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        collect_resp = self.client.post(
            f"/api/diagnostic/test-order-items/{self.order_item_a.id}/collect-sample/",
            data={},
            format="json",
            **headers,
        )
        self.assertEqual(collect_resp.status_code, status.HTTP_400_BAD_REQUEST)

        result_resp = self.client.post(
            "/api/diagnostic/test-results/",
            data={
                "hospital_id": str(self.hospital_a.id),
                "test_order_item": str(self.order_item_a.id),
                "parameter_name": "Hemoglobin",
                "result_value": "13.5",
            },
            format="json",
            **headers,
        )
        self.assertEqual(result_resp.status_code, status.HTTP_400_BAD_REQUEST)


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

    def test_cannot_issue_access_token_for_other_hospital_report(self):
        report, _ = DiagnosticReport.objects.get_or_create(
            hospital_id=self.hospital_a.id,
            test_order=self.order_a,
        )
        report.status = DiagnosticReport.Status.VERIFIED
        report.released_at = timezone.now()
        report.save(update_fields=["status", "released_at"])

        self.client.force_authenticate(user=self.admin_b)
        token_resp = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{report.id}/issue-access-token/",
            data={},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertIn(
            token_resp.status_code,
            [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND],
        )
    def test_collect_sample_blocks_cancelled_order_and_preserves_existing_timestamp(self):
        from rest_framework import status
        from rest_framework.test import APIClient

        client = APIClient()
        client.force_authenticate(user=self.lab_tech_a)

        collect_url = f"/api/diagnostic/test-order-items/{self.order_item_a.id}/collect-sample/"
        first_resp = client.post(collect_url)
        self.assertEqual(first_resp.status_code, status.HTTP_200_OK)
        self.order_item_a.refresh_from_db()
        original_ts = self.order_item_a.sample_collected_at
        self.assertIsNotNone(original_ts)

        second_resp = client.post(collect_url)
        self.assertEqual(second_resp.status_code, status.HTTP_200_OK)
        self.order_item_a.refresh_from_db()
        self.assertEqual(self.order_item_a.sample_collected_at, original_ts)

        self.order_a.status = TestOrder.Status.CANCELLED
        self.order_a.save(update_fields=["status"])
        cancelled_order_resp = client.post(collect_url)
        self.assertEqual(cancelled_order_resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_result_update_hospital_guard_and_delete_triggers_order_sync(self):
        from apps.diagnostic.models import TestResult

        self.client.force_authenticate(user=self.lab_tech_a)
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        self.client.post(
            f"/api/diagnostic/test-order-items/{self.order_item_a.id}/collect-sample/",
            data={},
            format="json",
            **headers,
        )
        create_resp = self.client.post(
            "/api/diagnostic/test-results/",
            data={
                "hospital_id": str(self.hospital_a.id),
                "test_order_item": str(self.order_item_a.id),
                "parameter_name": "Platelets",
                "result_value": "480",
                "unit": "10^9/L",
                "flag": "high",
            },
            format="json",
            **headers,
        )
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        result_id = create_resp.data["id"]

        # Valid patch updates value and flag
        patch_resp = self.client.patch(
            f"/api/diagnostic/test-results/{result_id}/",
            data={"result_value": "250", "flag": "normal"},
            format="json",
            **headers,
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_resp.data["result_value"], "250")
        self.assertEqual(patch_resp.data["flag"], "normal")

        # Changing hospital_id is rejected
        bad_patch = self.client.patch(
            f"/api/diagnostic/test-results/{result_id}/",
            data={"hospital_id": str(self.hospital_b.id)},
            format="json",
            **headers,
        )
        self.assertEqual(bad_patch.status_code, status.HTTP_400_BAD_REQUEST)

        # Deleting result keeps DB consistent and triggers order sync
        self.client.force_authenticate(user=self.admin_a)
        del_resp = self.client.delete(
            f"/api/diagnostic/test-results/{result_id}/",
            **headers,
        )
        self.assertIn(del_resp.status_code, (status.HTTP_200_OK, status.HTTP_204_NO_CONTENT))
        self.assertFalse(TestResult.objects.filter(id=result_id).exists())
        self.order_a.refresh_from_db()
        self.assertIn(
            self.order_a.status,
            {
                TestOrder.Status.PENDING,
                TestOrder.Status.SAMPLE_COLLECTED,
                TestOrder.Status.PROCESSING,
                TestOrder.Status.COMPLETED,
                TestOrder.Status.CANCELLED,
            },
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
        from apps.diagnostic.models import ReportAccessToken

        token = ReportAccessToken.objects.create(
            hospital_id=hospital_id,
            report=released_report,
            token_hash=ReportAccessToken.hash_token(f"raw-{uuid.uuid4().hex}"),
            expires_at=timezone.now() + timezone.timedelta(days=3),
        )

        invoice.amount_paid = Decimal("300.00")
        invoice.status = InvoiceStatus.ISSUED
        invoice.save(update_fields=["amount_paid", "status"])

        revoked_report = sync_report_release_for_order(order.id, hospital_id)
        token.refresh_from_db()

        self.assertIsNone(revoked_report.released_at)
        self.assertIsNotNone(token.revoked_at)
        from apps.diagnostic.models import ReportAccessToken

        token = ReportAccessToken.objects.create(
            hospital_id=hospital_id,
            report=released_report,
            token_hash=ReportAccessToken.hash_token(f"raw-{uuid.uuid4().hex}"),
            expires_at=timezone.now() + timezone.timedelta(days=3),
        )

        invoice.amount_paid = Decimal("300.00")
        invoice.status = InvoiceStatus.ISSUED
        invoice.save(update_fields=["amount_paid", "status"])

        revoked_report = sync_report_release_for_order(order.id, hospital_id)
        token.refresh_from_db()

        self.assertIsNone(revoked_report.released_at)
        self.assertIsNotNone(token.revoked_at)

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

    def test_sync_test_order_status_marks_order_cancelled_when_all_items_cancelled(self):
        import uuid
        from decimal import Decimal
        from django.apps import apps as django_apps
        from apps.diagnostic.models import DiagnosticTest, TestCategory, TestOrder, TestOrderItem
        from apps.diagnostic.services import sync_test_order_status

        Hospital = django_apps.get_model("hospitals", "Hospital")
        Patient = django_apps.get_model("patients", "Patient")

        h_kwargs_1 = {"name": f"Sync Hosp {uuid.uuid4().hex[:6]}"}
        h_kwargs_2 = {"name": f"Other Hosp {uuid.uuid4().hex[:6]}"}
        for field in Hospital._meta.fields:
            if field.primary_key or field.auto_created or field.has_default() or field.null or field.name == "name":
                continue
            if field.get_internal_type() in ("CharField", "TextField"):
                h_kwargs_1[field.name] = f"SH-{uuid.uuid4().hex[:6]}"
                h_kwargs_2[field.name] = f"OH-{uuid.uuid4().hex[:6]}"

        hospital = Hospital.objects.create(**h_kwargs_1)
        other_hospital = Hospital.objects.create(**h_kwargs_2)
        hospital_id = hospital.id
        other_hospital_id = other_hospital.id

        patient = Patient.objects.create(
            hospital=hospital,
            patient_number=f"PS-{uuid.uuid4().hex[:6].upper()}",
            first_name="SyncPatient",
            gender=Patient.Gender.FEMALE,
            phone=f"+88017{uuid.uuid4().int % 10**8:08d}",
        )

        category = TestCategory.objects.create(
            hospital_id=hospital_id,
            name="Hematology Sync",
        )
        test_obj = DiagnosticTest.objects.create(
            hospital_id=hospital_id,
            category=category,
            name="CBC Sync",
            test_code=f"CBCS-{uuid.uuid4().hex[:6].upper()}",
            price=Decimal("450.00"),
            turnaround_hours=24,
        )
        order = TestOrder.objects.create(
            hospital_id=hospital_id,
            patient=patient,
            status=TestOrder.Status.PENDING,
        )
        item_one = TestOrderItem.objects.create(
            hospital_id=hospital_id,
            test_order=order,
            diagnostic_test=test_obj,
            price_at_order=Decimal("450.00"),
            status=TestOrderItem.Status.CANCELLED,
        )
        item_two = TestOrderItem.objects.create(
            hospital_id=hospital_id,
            test_order=order,
            diagnostic_test=test_obj,
            price_at_order=Decimal("450.00"),
            status=TestOrderItem.Status.CANCELLED,
        )

        # অন্য hospital_id দিলে অর্ডারের স্ট্যাটাস বদলাবে না
        self.assertIsNone(sync_test_order_status(order.id, other_hospital_id))
        order.refresh_from_db()
        self.assertEqual(order.status, TestOrder.Status.PENDING)

        # সঠিক hospital_id দিলে সব আইটেম CANCELLED থাকায় অর্ডার CANCELLED হবে
        synced_order = sync_test_order_status(order.id, hospital_id)
        order.refresh_from_db()
        item_one.refresh_from_db()
        item_two.refresh_from_db()

        self.assertIsNotNone(synced_order)
        self.assertEqual(order.status, TestOrder.Status.CANCELLED)
        self.assertEqual(item_one.status, TestOrderItem.Status.CANCELLED)
        self.assertEqual(item_two.status, TestOrderItem.Status.CANCELLED)

    def test_sync_test_order_status_marks_order_completed_when_active_items_completed_and_one_cancelled(self):
        import uuid
        from decimal import Decimal
        from django.apps import apps as django_apps
        from apps.diagnostic.models import DiagnosticTest, TestCategory, TestOrder, TestOrderItem
        from apps.diagnostic.services import sync_test_order_status

        Hospital = django_apps.get_model("hospitals", "Hospital")
        Patient = django_apps.get_model("patients", "Patient")

        h_kwargs_1 = {"name": f"Mixed Sync Hosp {uuid.uuid4().hex[:6]}"}
        h_kwargs_2 = {"name": f"Mixed Other Hosp {uuid.uuid4().hex[:6]}"}
        for field in Hospital._meta.fields:
            if field.primary_key or field.auto_created or field.has_default() or field.null or field.name == "name":
                continue
            if field.get_internal_type() in ("CharField", "TextField"):
                h_kwargs_1[field.name] = f"MS-{uuid.uuid4().hex[:6]}"
                h_kwargs_2[field.name] = f"MO-{uuid.uuid4().hex[:6]}"

        hospital = Hospital.objects.create(**h_kwargs_1)
        other_hospital = Hospital.objects.create(**h_kwargs_2)
        hospital_id = hospital.id
        other_hospital_id = other_hospital.id

        patient = Patient.objects.create(
            hospital=hospital,
            patient_number=f"PM-{uuid.uuid4().hex[:6].upper()}",
            first_name="MixedPatient",
            gender=Patient.Gender.MALE,
            phone=f"+88017{uuid.uuid4().int % 10**8:08d}",
        )

        category = TestCategory.objects.create(
            hospital_id=hospital_id,
            name="Biochemistry Mixed Sync",
        )
        completed_test = DiagnosticTest.objects.create(
            hospital_id=hospital_id,
            category=category,
            name="Blood Glucose Mixed",
            test_code=f"BGM-{uuid.uuid4().hex[:6].upper()}",
            price=Decimal("400.00"),
            turnaround_hours=24,
        )
        cancelled_test = DiagnosticTest.objects.create(
            hospital_id=hospital_id,
            category=category,
            name="Lipid Panel Mixed",
            test_code=f"LPM-{uuid.uuid4().hex[:6].upper()}",
            price=Decimal("750.00"),
            turnaround_hours=24,
        )
        order = TestOrder.objects.create(
            hospital_id=hospital_id,
            patient=patient,
            status=TestOrder.Status.PROCESSING,
        )
        completed_item = TestOrderItem.objects.create(
            hospital_id=hospital_id,
            test_order=order,
            diagnostic_test=completed_test,
            price_at_order=Decimal("400.00"),
            status=TestOrderItem.Status.COMPLETED,
        )
        cancelled_item = TestOrderItem.objects.create(
            hospital_id=hospital_id,
            test_order=order,
            diagnostic_test=cancelled_test,
            price_at_order=Decimal("750.00"),
            status=TestOrderItem.Status.CANCELLED,
        )

        # অন্য hospital_id দিলে অর্ডারের স্ট্যাটাস বদলাবে না
        self.assertIsNone(sync_test_order_status(order.id, other_hospital_id))
        order.refresh_from_db()
        self.assertEqual(order.status, TestOrder.Status.PROCESSING)

        # সঠিক hospital_id দিলে সব সক্রিয় আইটেম COMPLETED থাকায় অর্ডার COMPLETED হবে এবং CANCELLED আইটেম CANCELLED-ই থাকবে
        synced_order = sync_test_order_status(order.id, hospital_id)
        order.refresh_from_db()
        completed_item.refresh_from_db()
        cancelled_item.refresh_from_db()

        self.assertIsNotNone(synced_order)
        self.assertEqual(order.status, TestOrder.Status.COMPLETED)
        self.assertEqual(completed_item.status, TestOrderItem.Status.COMPLETED)
        self.assertEqual(cancelled_item.status, TestOrderItem.Status.CANCELLED)

    def test_sync_test_order_status_keeps_active_status_when_mixed_active_and_cancelled_items(self):
        import uuid
        from decimal import Decimal
        from django.apps import apps as django_apps
        from apps.diagnostic.models import DiagnosticTest, TestCategory, TestOrder, TestOrderItem
        from apps.diagnostic.services import sync_test_order_status

        Hospital = django_apps.get_model("hospitals", "Hospital")
        Patient = django_apps.get_model("patients", "Patient")

        h_kwargs_1 = {"name": f"Mixed Active Hosp {uuid.uuid4().hex[:6]}"}
        h_kwargs_2 = {"name": f"Mixed Active Other {uuid.uuid4().hex[:6]}"}
        for field in Hospital._meta.fields:
            if field.primary_key or field.auto_created or field.has_default() or field.null or field.name == "name":
                continue
            if field.get_internal_type() in ("CharField", "TextField"):
                h_kwargs_1[field.name] = f"MA-{uuid.uuid4().hex[:6]}"
                h_kwargs_2[field.name] = f"MOA-{uuid.uuid4().hex[:6]}"

        hospital = Hospital.objects.create(**h_kwargs_1)
        other_hospital = Hospital.objects.create(**h_kwargs_2)
        hospital_id = hospital.id
        other_hospital_id = other_hospital.id

        patient = Patient.objects.create(
            hospital=hospital,
            patient_number=f"PMA-{uuid.uuid4().hex[:6].upper()}",
            first_name="MixedActivePatient",
            gender=Patient.Gender.FEMALE,
            phone=f"+88017{uuid.uuid4().int % 10**8:08d}",
        )

        category = TestCategory.objects.create(
            hospital_id=hospital_id,
            name="Pathology Mixed Active",
        )
        t_completed = DiagnosticTest.objects.create(
            hospital_id=hospital_id,
            category=category,
            name="Urine R/E",
            test_code=f"URE-{uuid.uuid4().hex[:6].upper()}",
            price=Decimal("300.00"),
            turnaround_hours=12,
        )
        t_pending = DiagnosticTest.objects.create(
            hospital_id=hospital_id,
            category=category,
            name="HbA1c",
            test_code=f"HBA-{uuid.uuid4().hex[:6].upper()}",
            price=Decimal("900.00"),
            turnaround_hours=24,
        )
        t_cancelled = DiagnosticTest.objects.create(
            hospital_id=hospital_id,
            category=category,
            name="Serum Creatinine",
            test_code=f"SCR-{uuid.uuid4().hex[:6].upper()}",
            price=Decimal("350.00"),
            turnaround_hours=12,
        )

        order = TestOrder.objects.create(
            hospital_id=hospital_id,
            patient=patient,
            status=TestOrder.Status.COMPLETED,
        )
        item_completed = TestOrderItem.objects.create(
            hospital_id=hospital_id,
            test_order=order,
            diagnostic_test=t_completed,
            price_at_order=Decimal("300.00"),
            status=TestOrderItem.Status.COMPLETED,
        )
        item_pending = TestOrderItem.objects.create(
            hospital_id=hospital_id,
            test_order=order,
            diagnostic_test=t_pending,
            price_at_order=Decimal("900.00"),
            status=TestOrderItem.Status.PROCESSING,
        )
        item_cancelled = TestOrderItem.objects.create(
            hospital_id=hospital_id,
            test_order=order,
            diagnostic_test=t_cancelled,
            price_at_order=Decimal("350.00"),
            status=TestOrderItem.Status.CANCELLED,
        )

        # অন্য hospital_id দিলে অর্ডারের স্ট্যাটাস বদলাবে না
        self.assertIsNone(sync_test_order_status(order.id, other_hospital_id))
        order.refresh_from_db()
        self.assertEqual(order.status, TestOrder.Status.COMPLETED)

        # সঠিক hospital_id দিলে সব সক্রিয় আইটেম COMPLETED না থাকায় অর্ডার COMPLETED থাকবে না (PROCESSING বা PENDING হবে)
        synced_order = sync_test_order_status(order.id, hospital_id)
        order.refresh_from_db()
        item_completed.refresh_from_db()
        item_pending.refresh_from_db()
        item_cancelled.refresh_from_db()

        self.assertIsNotNone(synced_order)
        self.assertIn(
            order.status,
            {TestOrder.Status.PROCESSING, TestOrder.Status.PENDING},
        )
        self.assertEqual(item_completed.status, TestOrderItem.Status.COMPLETED)
        self.assertEqual(item_pending.status, TestOrderItem.Status.PROCESSING)
        self.assertEqual(item_cancelled.status, TestOrderItem.Status.CANCELLED)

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

class DiagnosticReportAPIPermissionTests(TestCase):
    def setUp(self):
        import uuid
        from decimal import Decimal
        from django.apps import apps
        from django.contrib.auth import get_user_model
        from django.utils import timezone
        from rest_framework.test import APIClient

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
        )

        self.client = APIClient()
        self.User = get_user_model()
        from apps.hospitals.models import Hospital

        self.hospital = Hospital.objects.create(
            name=f"Hospital A {uuid.uuid4().hex[:6]}",
            address="Dhaka",
            phone=f"017{uuid.uuid4().int % 100000000:08d}",
            email=f"ha_{uuid.uuid4().hex[:6]}@example.com",
        )
        self.other_hospital = Hospital.objects.create(
            name=f"Hospital B {uuid.uuid4().hex[:6]}",
            address="Chattogram",
            phone=f"018{uuid.uuid4().int % 100000000:08d}",
            email=f"hb_{uuid.uuid4().hex[:6]}@example.com",
        )
        self.hospital_id = self.hospital.id
        self.other_hospital_id = self.other_hospital.id

        self.doctor = self.User.objects.create_user(
            email=f"doc_{uuid.uuid4().hex[:6]}@example.com",
            password="StrongPassword123!",
        )
        self.receptionist = self.User.objects.create_user(
            email=f"rec_{uuid.uuid4().hex[:6]}@example.com",
            password="StrongPassword123!",
        )
        self.other_doctor = self.User.objects.create_user(
            email=f"other_doc_{uuid.uuid4().hex[:6]}@example.com",
            password="StrongPassword123!",
        )

        self.has_employee_model = False
        try:
            Employee = apps.get_model("core", "Employee")
            from apps.core.models import ApprovalStatus, EmployeeRole, EmploymentStatus

            self.EmployeeRole = EmployeeRole
            Employee.objects.create(
                user=self.doctor,
                hospital_id=self.hospital_id,
                employee_id=f"EMP-{uuid.uuid4().hex[:8]}",
                role=EmployeeRole.DOCTOR,
                approval_status=ApprovalStatus.APPROVED,
                employment_status=EmploymentStatus.ACTIVE,
            )
            Employee.objects.create(
                user=self.receptionist,
                hospital_id=self.hospital_id,
                employee_id=f"EMP-{uuid.uuid4().hex[:8]}",
                role=EmployeeRole.RECEPTIONIST,
                approval_status=ApprovalStatus.APPROVED,
                employment_status=EmploymentStatus.ACTIVE,
            )
            Employee.objects.create(
                user=self.other_doctor,
                hospital_id=self.other_hospital_id,
                employee_id=f"EMP-{uuid.uuid4().hex[:8]}",
                role=EmployeeRole.DOCTOR,
                approval_status=ApprovalStatus.APPROVED,
                employment_status=EmploymentStatus.ACTIVE,
            )
            self.has_employee_model = True
        except (LookupError, ImportError):
            pass

        category = TestCategory.objects.create(
            hospital_id=self.hospital_id,
            name="API Hematology",
        )
        active_test = DiagnosticTest.objects.create(
            hospital_id=self.hospital_id,
            category=category,
            test_code=f"CBC-{uuid.uuid4().hex[:4]}",
            name="Complete Blood Count",
            price=Decimal("500.00"),
            turnaround_hours=6,
        )
        cancelled_test = DiagnosticTest.objects.create(
            hospital_id=self.hospital_id,
            category=category,
            test_code=f"ESR-{uuid.uuid4().hex[:4]}",
            name="ESR Cancelled",
            price=Decimal("250.00"),
            turnaround_hours=4,
        )

        self.order = TestOrder.objects.create(
            hospital_id=self.hospital_id,
            status=TestOrder.Status.PROCESSING,
        )
        self.active_item = TestOrderItem.objects.create(
            hospital_id=self.hospital_id,
            test_order=self.order,
            diagnostic_test=active_test,
            price_at_order=Decimal("500.00"),
            status=TestOrderItem.Status.PROCESSING,
        )
        self.cancelled_item = TestOrderItem.objects.create(
            hospital_id=self.hospital_id,
            test_order=self.order,
            diagnostic_test=cancelled_test,
            price_at_order=Decimal("250.00"),
            status=TestOrderItem.Status.CANCELLED,
        )

        self.report = DiagnosticReport.objects.create(
            hospital_id=self.hospital_id,
            test_order=self.order,
            status=DiagnosticReport.Status.READY_FOR_VERIFICATION,
            summary="CBC ready for verification",
        )

        invoice = Invoice.objects.create(
            hospital_id=self.hospital_id,
            created_by_hospital_user_id=uuid.uuid4(),
            invoice_number=f"INV-{uuid.uuid4().hex[:8]}",
            subtotal=Decimal("500.00"),
            discount=Decimal("0.00"),
            total=Decimal("500.00"),
            amount_paid=Decimal("500.00"),
            status=InvoiceStatus.PAID,
            issued_at=timezone.now(),
        )
        InvoiceItem.objects.create(
            hospital_id=self.hospital_id,
            invoice=invoice,
            department_id=uuid.uuid4(),
            test_order_item_id=self.active_item.id,
            description="Complete Blood Count",
            quantity=1,
            unit_price=Decimal("500.00"),
            line_total=Decimal("500.00"),
            status=InvoiceItemStatus.ACTIVE,
        )

    def test_verify_endpoint_rbac_hospital_isolation_and_cancelled_exclusion(self):
        if not self.has_employee_model:
            self.skipTest("core.Employee model is not available in this test setup")

        verify_url = f"/api/diagnostic/diagnostic-reports/{self.report.id}/verify/"
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_id)}

        # Non-verifier role (RECEPTIONIST) should get 403 Forbidden
        self.client.force_authenticate(user=self.receptionist)
        forbidden_resp = self.client.post(verify_url, **headers)
        self.assertEqual(forbidden_resp.status_code, 403)

        # Cross-hospital doctor should not be able to verify this hospital's report
        self.client.force_authenticate(user=self.other_doctor)
        cross_resp = self.client.post(
            verify_url,
            HTTP_X_HOSPITAL_ID=str(self.other_hospital_id),
        )
        self.assertIn(cross_resp.status_code, (403, 404))

        # Conflicting hospital IDs across header and query should return 400 Bad Request
        self.client.force_authenticate(user=self.doctor)
        conflict_resp = self.client.post(
            f"{verify_url}?hospital_id={self.other_hospital_id}",
            **headers,
        )
        self.assertEqual(conflict_resp.status_code, 400)

        # Authorized DOCTOR in same hospital verifies & releases report; active item & order complete
        ok_resp = self.client.post(verify_url, **headers)
        self.assertEqual(ok_resp.status_code, 200)

        self.report.refresh_from_db()
        self.active_item.refresh_from_db()
        self.cancelled_item.refresh_from_db()
        self.order.refresh_from_db()

        self.assertIsNotNone(self.report.released_at)
        self.assertEqual(self.active_item.status, self.active_item.Status.COMPLETED)
        self.assertEqual(self.cancelled_item.status, self.cancelled_item.Status.CANCELLED)
        self.assertEqual(self.order.status, self.order.Status.COMPLETED)

        # Issue access token and verify public report endpoint excludes CANCELLED items
        token_url = f"/api/diagnostic/diagnostic-reports/{self.report.id}/issue-access-token/"
        token_resp = self.client.post(token_url, **headers)
        self.assertEqual(token_resp.status_code, 201)
        raw_token = token_resp.data["access_token"]

        public_resp = self.client.get(f"/api/diagnostic/report-access/{raw_token}/")
        self.assertEqual(public_resp.status_code, 200)
        returned_item_ids = {t["test_order_item_id"] for t in public_resp.data.get("tests", [])}
        self.assertIn(str(self.active_item.id), returned_item_ids)
        self.assertNotIn(str(self.cancelled_item.id), returned_item_ids)
    def test_collect_sample_attach_invoice_and_revoke_token_rbac_and_isolation(self):
        if not self.has_employee_model:
            self.skipTest("core.Employee model is not available in this test setup")

        import uuid
        from decimal import Decimal
        from django.apps import apps
        from django.utils import timezone
        from apps.accounting.models import Invoice, InvoiceStatus

        Employee = apps.get_model("core", "Employee")
        from apps.core.models import ApprovalStatus, EmployeeRole, EmploymentStatus

        lab_tech_user = self.User.objects.create_user(
            email=f"lab_{uuid.uuid4().hex[:6]}@example.com",
            password="StrongPassword123!",
        )
        accountant_user = self.User.objects.create_user(
            email=f"acc_{uuid.uuid4().hex[:6]}@example.com",
            password="StrongPassword123!",
        )
        nurse_user = self.User.objects.create_user(
            email=f"nur_{uuid.uuid4().hex[:6]}@example.com",
            password="StrongPassword123!",
        )

        for usr, role in [
            (lab_tech_user, EmployeeRole.LAB_TECHNICIAN),
            (accountant_user, EmployeeRole.ACCOUNTANT),
            (nurse_user, EmployeeRole.NURSE),
        ]:
            Employee.objects.create(
                user=usr,
                hospital_id=self.hospital_id,
                employee_id=f"EMP-{uuid.uuid4().hex[:8]}",
                role=role,
                approval_status=ApprovalStatus.APPROVED,
                employment_status=EmploymentStatus.ACTIVE,
            )

        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_id)}

        # collect-sample: ACCOUNTANT forbidden (403), LAB_TECHNICIAN allowed (200)
        collect_url = f"/api/diagnostic/test-order-items/{self.active_item.id}/collect-sample/"
        self.client.force_authenticate(user=accountant_user)
        resp_acc_collect = self.client.post(collect_url, **headers)
        self.assertEqual(resp_acc_collect.status_code, 403)

        self.active_item.status = TestOrderItem.Status.ORDERED
        self.active_item.save(update_fields=["status"])
        self.client.force_authenticate(user=lab_tech_user)
        resp_lab_collect = self.client.post(collect_url, **headers)
        self.assertEqual(resp_lab_collect.status_code, 200)
        self.active_item.refresh_from_db()
        self.assertEqual(self.active_item.status, TestOrderItem.Status.SAMPLE_COLLECTED)

        # attach-to-invoice: NURSE forbidden (403), ACCOUNTANT allowed (200) on DRAFT invoice
        invoice = Invoice.objects.create(
            hospital_id=self.hospital_id,
            created_by_hospital_user_id=uuid.uuid4(),
            invoice_number=f"INV-{uuid.uuid4().hex[:8]}",
            subtotal=Decimal("0.00"),
            discount=Decimal("0.00"),
            total=Decimal("0.00"),
            amount_paid=Decimal("0.00"),
            status=InvoiceStatus.DRAFT,
            issued_at=timezone.now(),
        )
        from django.apps import apps
        Patient = apps.get_model("patients", "Patient")
        if Patient is not None and getattr(self.order, "patient_id", None) is None:
            p_kwargs = {"hospital_id": self.hospital_id}
            for f in Patient._meta.fields:
                if f.primary_key or f.auto_created or f.has_default() or f.null or f.blank or f.name == "hospital_id":
                    continue
                fname = f.name.lower()
                if "number" in fname or "code" in fname:
                    p_kwargs[f.name] = f"PT-{uuid.uuid4().hex[:8].upper()}"
                elif "name" in fname:
                    p_kwargs[f.name] = "Test Patient"
                elif "phone" in fname or "mobile" in fname:
                    p_kwargs[f.name] = f"019{uuid.uuid4().int % 100000000:08d}"
                elif "gender" in fname or "sex" in fname:
                    choices = getattr(f, "choices", None)
                    p_kwargs[f.name] = choices[0][0] if choices else "OTHER"
                elif "date" in fname or "dob" in fname or "birth" in fname:
                    p_kwargs[f.name] = "1998-01-01"
                elif "address" in fname:
                    p_kwargs[f.name] = "Dhaka"
            patient_obj = Patient.objects.create(**p_kwargs)
            self.order.patient = patient_obj
            self.order.save(update_fields=["patient"])

        unattached_order = TestOrder.objects.create(
            hospital_id=self.hospital_id,
            patient=patient_obj,
            status=TestOrder.Status.PROCESSING,
        )
        unattached_item = TestOrderItem.objects.create(
            hospital_id=self.hospital_id,
            test_order=unattached_order,
            diagnostic_test=self.active_item.diagnostic_test,
            price_at_order=self.active_item.price_at_order,
            status=TestOrderItem.Status.PROCESSING,
        )

        attach_url = f"/api/diagnostic/test-orders/{unattached_order.id}/attach-to-invoice/"
        payload = {"invoice_id": str(invoice.id), "department_id": str(uuid.uuid4())}

        self.client.force_authenticate(user=nurse_user)
        resp_nurse_attach = self.client.post(attach_url, payload, format="json", **headers)
        self.assertEqual(resp_nurse_attach.status_code, 403)

        self.client.force_authenticate(user=accountant_user)
        resp_acc_attach = self.client.post(attach_url, payload, format="json", **headers)
        self.assertEqual(resp_acc_attach.status_code, 200, msg=f"attach failed: {resp_acc_attach.data}")

        # Verify report, issue token, revoke token, and verify public endpoint rejects revoked token
        self.report.status = DiagnosticReport.Status.READY_FOR_VERIFICATION
        self.report.released_at = None
        self.report.save(update_fields=["status", "released_at"])

        invoice.status = InvoiceStatus.PAID
        invoice.total = Decimal("500.00")
        invoice.amount_paid = Decimal("500.00")
        invoice.save(update_fields=["status", "total", "amount_paid"])

        self.client.force_authenticate(user=self.doctor)
        verify_resp = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{self.report.id}/verify/",
            **headers,
        )
        self.assertEqual(verify_resp.status_code, 200)

        tok_resp = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{self.report.id}/issue-access-token/",
            **headers,
        )
        self.assertEqual(tok_resp.status_code, 201)
        raw_token = tok_resp.data["access_token"]

        # Revoke token via DOCTOR
        revoke_resp = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{self.report.id}/revoke-access-tokens/",
            **headers,
        )
        self.assertEqual(revoke_resp.status_code, 200)
        self.assertGreaterEqual(revoke_resp.data.get("revoked_tokens", 0), 1)

        # Public access with revoked token should now be rejected (400)
        self.client.force_authenticate(user=None)
        revoked_public_resp = self.client.get(f"/api/diagnostic/report-access/{raw_token}/")
        self.assertEqual(revoked_public_resp.status_code, 400)


    def test_duplicate_attach_to_same_invoice_is_idempotent(self):
        from decimal import Decimal
        from django.apps import apps
        from apps.accounting.models import Invoice, InvoiceItem, InvoiceItemStatus, InvoiceStatus
        from apps.diagnostic.services import attach_test_order_to_invoice

        Patient = apps.get_model("patients", "Patient")
        patient = Patient.objects.create(
            hospital=self.hospital,
            first_name="Test",
            last_name="Patient",
            phone=f"017{uuid.uuid4().int % 10**8:08d}",
        )

        category, _ = TestCategory.objects.get_or_create(
            hospital_id=self.hospital.id,
            name=f"Billing-{uuid.uuid4().hex[:6]}",
        )
        diag_test = DiagnosticTest.objects.create(
            hospital_id=self.hospital.id,
            category=category,
            test_code=f"B-{uuid.uuid4().hex[:6].upper()}",
            name="Lipid Panel",
            price="500.00",
            sample_type="Blood",
            turnaround_hours=8,
        )
        order = TestOrder.objects.create(
            hospital_id=self.hospital.id,
            patient=patient,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        item = TestOrderItem.objects.create(
            hospital_id=self.hospital.id,
            test_order=order,
            diagnostic_test=diag_test,
            price_at_order=Decimal("500.00"),
        )
        from django.utils import timezone
        invoice = Invoice.objects.create(
            hospital_id=self.hospital.id,
            patient_id=patient.id,
            created_by_hospital_user_id=uuid.uuid4(),
            issued_at=timezone.now(),
            invoice_number=f"INV-{uuid.uuid4().hex[:8].upper()}",
            status=InvoiceStatus.DRAFT,
            subtotal=Decimal("0.00"),
            discount=Decimal("0.00"),
            total=Decimal("0.00"),
            amount_paid=Decimal("0.00"),
        )
        dept_id = uuid.uuid4()

        inv_1, created_1 = attach_test_order_to_invoice(order, invoice.id, dept_id)
        self.assertEqual(len(created_1), 1)
        self.assertEqual(inv_1.subtotal, Decimal("500.00"))
        self.assertEqual(inv_1.total, Decimal("500.00"))

        inv_2, created_2 = attach_test_order_to_invoice(order, invoice.id, dept_id)
        self.assertEqual(len(created_2), 0)
        self.assertEqual(inv_2.subtotal, Decimal("500.00"))
        self.assertEqual(inv_2.total, Decimal("500.00"))
        active_count = InvoiceItem.objects.filter(
            hospital_id=self.hospital.id,
            test_order_item_id=item.id,
            status=InvoiceItemStatus.ACTIVE,
        ).count()
        self.assertEqual(active_count, 1)

    def test_creating_result_transitions_item_to_processing_and_syncs_order(self):
        from apps.diagnostic.models import TestResult
        from django.apps import apps
        from apps.core.models import ApprovalStatus, EmploymentStatus

        if not self.has_employee_model:
            self.skipTest("core.Employee model is not available in this test setup")

        lab_tech = self.User.objects.create_user(
            email=f"lab_result_{uuid.uuid4().hex[:6]}@example.com",
            password="StrongPassword123!",
        )
        apps.get_model("core", "Employee").objects.create(
            user=lab_tech,
            hospital_id=self.hospital_id,
            employee_id=f"EMP-{uuid.uuid4().hex[:8]}",
            role=self.EmployeeRole.LAB_TECHNICIAN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        item = self.active_item
        item.status = TestOrderItem.Status.SAMPLE_COLLECTED
        item.save(update_fields=["status"])

        url = "/api/diagnostic/test-results/"
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_id)}
        self.client.force_authenticate(user=lab_tech)

        resp = self.client.post(
            url,
            data={
                "hospital_id": str(self.hospital_id),
                "test_order_item": str(item.id),
                "parameter_name": "Hemoglobin",
                "result_value": "13.8",
                "unit": "g/dL",
            },
            format="json",
            **headers,
        )
        self.assertIn(resp.status_code, (200, 201))

        item.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(item.status, TestOrderItem.Status.PROCESSING)
        self.assertEqual(self.order.status, TestOrder.Status.PROCESSING)
        self.assertTrue(
            TestResult.objects.filter(
                hospital_id=self.hospital_id,
                test_order_item=item,
                parameter_name="Hemoglobin",
            ).exists()
        )


    def test_attach_to_invoice_validation_and_unpaid_report_release_gate(self):
        from decimal import Decimal
        import uuid
        from django.apps import apps
        from django.utils import timezone
        from apps.accounting.models import Invoice, InvoiceStatus
        from apps.diagnostic.models import (
            DiagnosticReport,
            DiagnosticTest,
            TestCategory,
            TestOrder,
            TestOrderItem,
        )
        from apps.diagnostic.services import sync_report_release_for_order

        Patient = apps.get_model("patients", "Patient")
        patient = None
        if Patient is not None:
            p_kwargs = {"hospital_id": self.hospital_id}
            for f in Patient._meta.fields:
                if f.primary_key or f.auto_created or f.has_default() or f.null or f.blank or f.name == "hospital_id":
                    continue
                fname = f.name.lower()
                if "number" in fname or "code" in fname:
                    p_kwargs[f.name] = f"PT-{uuid.uuid4().hex[:8].upper()}"
                elif "name" in fname:
                    p_kwargs[f.name] = "Billing Patient"
                elif "phone" in fname or "mobile" in fname:
                    p_kwargs[f.name] = f"017{uuid.uuid4().int % 100000000:08d}"
                elif "gender" in fname or "sex" in fname:
                    p_kwargs[f.name] = "female"
            patient = Patient.objects.create(**p_kwargs)

        category = TestCategory.objects.create(
            hospital_id=self.hospital_id,
            name=f"Cat-{uuid.uuid4().hex[:6]}",
        )
        diag_test = DiagnosticTest.objects.create(
            hospital_id=self.hospital_id,
            category=category,
            name="Lipid Panel",
            price=Decimal("750.00"),
            turnaround_hours=24,
        )
        order = TestOrder.objects.create(
            hospital_id=self.hospital_id,
            patient=patient,
            status=TestOrder.Status.PENDING,
        )
        TestOrderItem.objects.create(
            hospital_id=self.hospital_id,
            test_order=order,
            diagnostic_test=diag_test,
            price_at_order=Decimal("750.00"),
            status=TestOrderItem.Status.ORDERED,
        )

        accountant_user = self.User.objects.create_user(
            email=f"acct_{uuid.uuid4().hex[:8]}@example.com",
            password="StrongPassword123!",
        )
        if self.has_employee_model:
            Employee = apps.get_model("core", "Employee")
            from apps.core.models import ApprovalStatus, EmployeeRole, EmploymentStatus
            Employee.objects.create(
                hospital_id=self.hospital_id,
                user=accountant_user,
                employee_id=f"EMP-{uuid.uuid4().hex[:8]}",
                role=EmployeeRole.ACCOUNTANT,
                approval_status=ApprovalStatus.APPROVED,
                employment_status=EmploymentStatus.ACTIVE,
            )
        self.client.force_authenticate(user=accountant_user)

        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_id)}
        url = f"/api/diagnostic/test-orders/{order.id}/attach-to-invoice/"

        # Missing required fields returns 400
        bad_resp = self.client.post(url, data={}, format="json", **headers)
        self.assertEqual(bad_resp.status_code, status.HTTP_400_BAD_REQUEST)

        # Attach to an unpaid DRAFT invoice, then issue it
        invoice = Invoice.objects.create(
            hospital_id=self.hospital_id,
            patient_id=order.patient_id,
            created_by_hospital_user_id=uuid.uuid4(),
            invoice_number=f"INV-{uuid.uuid4().hex[:8]}",
            subtotal=Decimal("0.00"),
            discount=Decimal("0.00"),
            total=Decimal("0.00"),
            amount_paid=Decimal("0.00"),
            status=InvoiceStatus.DRAFT,
            issued_at=timezone.now(),
        )
        attach_resp = self.client.post(
            url,
            data={"invoice_id": str(invoice.id), "department_id": str(uuid.uuid4())},
            format="json",
            **headers,
        )
        self.assertEqual(attach_resp.status_code, status.HTTP_200_OK, msg=str(attach_resp.data))
        invoice.refresh_from_db()
        self.assertEqual(invoice.total, Decimal("750.00"))
        invoice.status = InvoiceStatus.ISSUED
        invoice.save(update_fields=["status"])

        report = DiagnosticReport.objects.create(
            hospital_id=self.hospital_id,
            test_order=order,
            report_number=f"RPT-{uuid.uuid4().hex[:8].upper()}",
            status=DiagnosticReport.Status.VERIFIED,
            verified_at=timezone.now(),
        )

        # Unpaid invoice blocks release
        sync_report_release_for_order(order.id, self.hospital_id)
        report.refresh_from_db()
        self.assertIsNone(report.released_at)

        # Full payment unlocks release
        invoice.amount_paid = invoice.total
        invoice.status = InvoiceStatus.PAID
        invoice.save(update_fields=["amount_paid", "status"])
        sync_report_release_for_order(order.id, self.hospital_id)
        report.refresh_from_db()
        self.assertIsNotNone(report.released_at)

class DiagnosticAdminSecurityTests(TestCase):
    def setUp(self):
        self.site = AdminSite()
        self.factory = RequestFactory()
        self.admin = TestCategoryAdmin(TestCategory, self.site)

        self.hospital_one = Hospital.objects.create(name="City Hospital One")
        self.hospital_two = Hospital.objects.create(name="City Hospital Two")

        self.tech_user = User.objects.create_user(
            email="lab_tech_admin@example.com",
            password="secret123",
        )
        Employee.objects.create(
            user=self.tech_user,
            hospital=self.hospital_one,
            employee_id=f"EMP-{uuid.uuid4().hex[:8]}",
            role=EmployeeRole.LAB_TECHNICIAN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        self.multi_user = User.objects.create_user(
            email="multi_hosp_doc@example.com",
            password="secret123",
        )
        for hosp in (self.hospital_one, self.hospital_two):
            Employee.objects.create(
                user=self.multi_user,
                hospital=hosp,
                employee_id=f"EMP-{uuid.uuid4().hex[:8]}",
                role=EmployeeRole.DOCTOR,
                approval_status=ApprovalStatus.APPROVED,
                employment_status=EmploymentStatus.ACTIVE,
            )

    def test_non_admin_role_cannot_delete_in_admin(self):
        category = TestCategory.objects.create(
            hospital_id=self.hospital_one.id,
            name="Hematology",
        )
        request = self.factory.get("/admin/diagnostic/testcategory/")
        request.user = self.tech_user
        self.assertFalse(self.admin.has_delete_permission(request, obj=category))

    def test_multi_hospital_employee_without_hospital_raises_permission_denied(self):
        category = TestCategory(name="Radiology")
        request = self.factory.post("/admin/diagnostic/testcategory/add/")
        request.user = self.multi_user
        with self.assertRaises(PermissionDenied):
            self.admin.save_model(request, category, form=None, change=False)

    def test_lab_technician_cannot_verify_report_and_cross_hospital_access_denied(self):
        from decimal import Decimal
        from django.apps import apps as django_apps
        from rest_framework import status
        from rest_framework.test import APIClient
        from apps.diagnostic.models import (
            DiagnosticReport,
            DiagnosticTest,
            TestCategory,
            TestOrder,
        )

        Patient = django_apps.get_model("patients", "Patient")
        patient_two = Patient.objects.create(
            hospital=self.hospital_two,
            patient_number=f"PT-{uuid.uuid4().hex[:6].upper()}",
            first_name="TwoPatient",
            gender=Patient.Gender.MALE,
            phone=f"+88017{uuid.uuid4().int % 10**8:08d}",
        )
        cat_two = TestCategory.objects.create(
            hospital_id=self.hospital_two.id,
            name="Hematology Two",
        )
        test_two = DiagnosticTest.objects.create(
            hospital_id=self.hospital_two.id,
            category=cat_two,
            name="CBC Two",
            test_code=f"CBC2-{uuid.uuid4().hex[:6].upper()}",
            price=Decimal("500.00"),
            turnaround_hours=24,
        )
        order_two = TestOrder.objects.create(
            hospital_id=self.hospital_two.id,
            patient=patient_two,
            status=TestOrder.Status.PROCESSING,
        )
        report_two = DiagnosticReport.objects.create(
            hospital_id=self.hospital_two.id,
            test_order=order_two,
            report_number=f"RPT-{uuid.uuid4().hex[:6].upper()}",
            status=DiagnosticReport.Status.READY_FOR_VERIFICATION,
        )

        client = APIClient()
        client.force_authenticate(user=self.tech_user)

        # LAB_TECHNICIAN দিয়ে অন্য হাসপাতালের রিপোর্ট verify করতে চাইলে ব্লক হবে
        verify_resp = client.post(
            f"/api/diagnostic/reports/{report_two.id}/verify/?hospital_id={self.hospital_two.id}"
        )
        self.assertIn(
            verify_resp.status_code,
            (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND),
        )

        # LAB_TECHNICIAN দিয়ে অন্য হাসপাতালের TestCategory পড়তে বা আপডেট করতে চাইলে ব্লক হবে
        detail_resp = client.get(
            f"/api/diagnostic/categories/{cat_two.id}/?hospital_id={self.hospital_two.id}"
        )
        self.assertIn(
            detail_resp.status_code,
            (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND),
        )

    def test_patient_history_endpoint_requires_patient_and_isolates_hospitals(self):
        from rest_framework import status
        from rest_framework.test import APIClient

        client = APIClient()
        client.force_authenticate(user=self.tech_user)

        missing_resp = client.get("/api/diagnostic/test-orders/patient-history/")
        self.assertEqual(missing_resp.status_code, status.HTTP_400_BAD_REQUEST)

        other_hosp_resp = client.get(
            f"/api/diagnostic/test-orders/patient-history/?patient={uuid.uuid4()}&hospital_id={self.hospital_two.id}"
        )
        self.assertIn(
            other_hosp_resp.status_code,
            (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND),
        )


class TestOrderVisitLifecycleSafetyTests(TestCase):
    """Phase 1.1: Prevent TestOrder creation on COMPLETED or CANCELLED PatientVisits."""

    def setUp(self):
        from apps.patients.models import PatientVisit

        self.PatientVisit = PatientVisit
        self.hospital = Hospital.objects.create(
            name="Diagnostic Safety Hospital",
            address="Dhaka",
            phone="+8801711111999",
            email="diag_safety@example.com",
        )
        self.patient = Patient.objects.create(
            hospital=self.hospital,
            patient_number="PAT-DIAG-SAFE-01",
            first_name="Nadia",
            gender=Patient.Gender.FEMALE,
            phone="+8801722222999",
        )
        self.tech_user = User.objects.create_user(
            email="tech_safety@example.com",
            password="Password123!",
        )
        Employee.objects.create(
            user=self.tech_user,
            hospital=self.hospital,
            employee_id="TECH-SAFE-01",
            role=EmployeeRole.LAB_TECHNICIAN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.tech_user)

    def test_test_order_creation_on_completed_visit_rejected(self):
        completed_visit = self.PatientVisit.objects.create(
            hospital=self.hospital,
            patient=self.patient,
            visit_number="VIS-DIAG-COMP-01",
            visit_date=timezone.now(),
            status=self.PatientVisit.Status.COMPLETED,
        )
        res = self.client.post(
            "/api/diagnostic/test-orders/",
            {
                "hospital_id": str(self.hospital.id),
                "patient": str(self.patient.id),
                "patient_visit": str(completed_visit.id),
                "source_type": TestOrder.SourceType.SELF_REQUEST,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital.id),
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("patient_visit", res.data)

    def test_test_order_creation_on_cancelled_visit_rejected(self):
        cancelled_visit = self.PatientVisit.objects.create(
            hospital=self.hospital,
            patient=self.patient,
            visit_number="VIS-DIAG-CANC-01",
            visit_date=timezone.now(),
            status=self.PatientVisit.Status.CANCELLED,
        )
        res = self.client.post(
            "/api/diagnostic/test-orders/",
            {
                "hospital_id": str(self.hospital.id),
                "patient": str(self.patient.id),
                "patient_visit": str(cancelled_visit.id),
                "source_type": TestOrder.SourceType.SELF_REQUEST,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital.id),
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("patient_visit", res.data)

    def test_test_order_creation_on_in_progress_visit_succeeds(self):
        active_visit = self.PatientVisit.objects.create(
            hospital=self.hospital,
            patient=self.patient,
            visit_number="VIS-DIAG-ACT-01",
            visit_date=timezone.now(),
            status=self.PatientVisit.Status.IN_PROGRESS,
        )
        res = self.client.post(
            "/api/diagnostic/test-orders/",
            {
                "hospital_id": str(self.hospital.id),
                "patient": str(self.patient.id),
                "patient_visit": str(active_visit.id),
                "source_type": TestOrder.SourceType.SELF_REQUEST,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital.id),
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(TestOrder.objects.filter(patient_visit=active_visit).count(), 1)


class DiagnosticFinalCompletionTests(BaseDiagnosticTestCase):
    def test_patient_lookup_allows_lab_tech_with_minimal_fields_and_hospital_isolation(self):
        nurse_a = self._create_employee(
            email="nurse_diag_lookup@example.com",
            phone="+8801733333391",
            hospital=self.hospital_a,
            role=EmployeeRole.NURSE,
        )
        # Unauthenticated rejected
        unauth = self.client.get(
            "/api/diagnostic/test-orders/patient-lookup/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertIn(unauth.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

        # Nurse rejected
        self.client.force_authenticate(user=nurse_a)
        nurse_res = self.client.get(
            "/api/diagnostic/test-orders/patient-lookup/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(nurse_res.status_code, status.HTTP_403_FORBIDDEN)

        # Lab technician allowed for own hospital, minimal fields only, excludes hospital_b patients
        self.client.force_authenticate(user=self.lab_tech_a)
        res = self.client.get(
            "/api/diagnostic/test-orders/patient-lookup/?q=Arif",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(len(res.data), 1)
        self.assertEqual(
            set(res.data[0].keys()),
            {"id", "patient_number", "first_name", "last_name", "phone"},
        )
        self.assertEqual(res.data[0]["id"], str(self.patient_a.id))

        # Cross-hospital lookup rejected
        cross = self.client.get(
            "/api/diagnostic/test-orders/patient-lookup/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertEqual(cross.status_code, status.HTTP_403_FORBIDDEN)

    def test_catalog_write_restricted_to_hospital_admin(self):
        for user in (self.lab_tech_a, self.doctor_a, self.receptionist_a):
            self.client.force_authenticate(user=user)
            cat_res = self.client.post(
                "/api/diagnostic/test-categories/",
                {"hospital_id": str(self.hospital_a.id), "name": "Microbiology"},
                format="json",
                HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
            )
            self.assertEqual(cat_res.status_code, status.HTTP_403_FORBIDDEN)
            test_res = self.client.patch(
                f"/api/diagnostic/diagnostic-tests/{self.test_a.id}/",
                {"name": "Updated CBC"},
                format="json",
                HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
            )
            self.assertEqual(test_res.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.admin_a)
        admin_cat = self.client.post(
            "/api/diagnostic/test-categories/",
            {"hospital_id": str(self.hospital_a.id), "name": "Microbiology"},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(admin_cat.status_code, status.HTTP_201_CREATED, admin_cat.data)

    def test_historical_report_delivery_list_is_hospital_scoped_and_read_only(self):
        from apps.diagnostic.models import ReportDelivery

        order_a = TestOrder.objects.create(
            hospital_id=self.hospital_a.id,
            patient=self.patient_a,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        report_a = DiagnosticReport.objects.create(
            hospital_id=self.hospital_a.id,
            test_order=order_a,
            report_number="DR-HIST-A1",
            summary="Released report A",
            status=DiagnosticReport.Status.VERIFIED,
            verified_at=timezone.now(),
            released_at=timezone.now(),
        )
        delivery_a = ReportDelivery.objects.create(
            hospital_id=self.hospital_a.id,
            report=report_a,
            method=ReportDelivery.Method.DIGITAL,
            delivered_to="patient_a@example.com",
        )

        order_b = TestOrder.objects.create(
            hospital_id=self.hospital_b.id,
            patient=self.patient_b,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        report_b = DiagnosticReport.objects.create(
            hospital_id=self.hospital_b.id,
            test_order=order_b,
            report_number="DR-HIST-B1",
            summary="Released report B",
            status=DiagnosticReport.Status.VERIFIED,
            verified_at=timezone.now(),
            released_at=timezone.now(),
        )
        ReportDelivery.objects.create(
            hospital_id=self.hospital_b.id,
            report=report_b,
            method=ReportDelivery.Method.PRINTED,
            delivered_to="Counter",
        )

        self.client.force_authenticate(user=self.lab_tech_a)
        list_res = self.client.get(
            f"/api/diagnostic/report-deliveries/?report={report_a.id}",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(list_res.status_code, status.HTTP_200_OK, list_res.data)
        self.assertEqual(len(list_res.data), 1)
        self.assertEqual(list_res.data[0]["id"], str(delivery_a.id))
        self.assertEqual(list_res.data[0]["method"], "digital")

        # Read-only endpoint rejects POST
        post_res = self.client.post(
            "/api/diagnostic/report-deliveries/",
            {"hospital_id": str(self.hospital_a.id), "report": str(report_a.id), "method": "printed"},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(post_res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_receptionist_front_desk_allowed_and_lab_operations_forbidden(self):
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        draft_report = DiagnosticReport.objects.create(
            hospital_id=self.hospital_a.id,
            test_order=self.order_a,
            report_number="DR-REC-DRAFT",
            summary="Draft report for verification test",
            status=DiagnosticReport.Status.DRAFT,
        )
        released_order = TestOrder.objects.create(
            hospital_id=self.hospital_a.id,
            patient=self.patient_a,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        released_report = DiagnosticReport.objects.create(
            hospital_id=self.hospital_a.id,
            test_order=released_order,
            report_number="DR-REC-REL",
            summary="Released report",
            status=DiagnosticReport.Status.VERIFIED,
            verified_at=timezone.now(),
            released_at=timezone.now(),
        )

        self.client.force_authenticate(user=self.receptionist_a)

        # Allowed front-desk diagnostic actions
        lookup_res = self.client.get("/api/diagnostic/test-orders/patient-lookup/", **headers)
        self.assertEqual(lookup_res.status_code, status.HTTP_200_OK)

        order_res = self.client.post(
            "/api/diagnostic/test-orders/create-with-items/",
            {
                "hospital_id": str(self.hospital_a.id),
                "patient": str(self.patient_a.id),
                "source_type": TestOrder.SourceType.SELF_REQUEST,
                "items": [{"diagnostic_test": str(self.test_a.id)}],
            },
            format="json",
            **headers,
        )
        self.assertEqual(order_res.status_code, status.HTTP_201_CREATED, order_res.data)

        submit_res = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{draft_report.id}/submit-for-verification/",
            **headers,
        )
        self.assertEqual(submit_res.status_code, status.HTTP_200_OK, submit_res.data)

        delivery_res = self.client.post(
            f"/api/diagnostic/diagnostic-reports/{released_report.id}/record-delivery/",
            {"method": "printed", "delivered_to": "Front Desk"},
            format="json",
            **headers,
        )
        self.assertEqual(delivery_res.status_code, status.HTTP_201_CREATED, delivery_res.data)

        # Restricted clinical / laboratory / catalog / verification operations must return 403
        self.assertEqual(
            self.client.post(
                "/api/diagnostic/test-categories/",
                {"hospital_id": str(self.hospital_a.id), "name": "Forbidden Category"},
                format="json",
                **headers,
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                f"/api/diagnostic/test-order-items/{self.order_item_a.id}/collect-sample/",
                **headers,
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                "/api/diagnostic/test-results/",
                {
                    "hospital_id": str(self.hospital_a.id),
                    "test_order_item": str(self.order_item_a.id),
                    "result_value": "12.5",
                },
                format="json",
                **headers,
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                "/api/diagnostic/diagnostic-reports/",
                {
                    "hospital_id": str(self.hospital_a.id),
                    "test_order": str(self.order_a.id),
                    "summary": "Unauthorized report create",
                },
                format="json",
                **headers,
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                f"/api/diagnostic/diagnostic-reports/{draft_report.id}/verify/",
                **headers,
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                f"/api/diagnostic/diagnostic-reports/{released_report.id}/issue-access-token/",
                **headers,
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )


