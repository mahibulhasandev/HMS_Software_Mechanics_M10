import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.clinic.models import Consultation, Diagnosis, Prescription, PrescriptionItem
from apps.core.models import (
    ApprovalStatus,
    Department,
    DepartmentType,
    Employee,
    EmployeeRole,
    EmploymentStatus,
)
from apps.diagnostic.models import (
    DiagnosticReport,
    DiagnosticTest,
    TestCategory,
    TestOrder,
    TestOrderItem,
    TestResult,
)
from apps.doctors.models import Doctor, DoctorDepartment
from apps.hospitals.models import Hospital
from apps.patients.models import Patient, PatientVisit
from apps.pharmacy.models import Manufacturer, Medicine, MedicineCategory

User = get_user_model()


class PatientHistoryAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-HIST-A",
            name="History Hospital A",
            address="Dhaka",
            phone="01755000001",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-HIST-B",
            name="History Hospital B",
            address="Sylhet",
            phone="01755000002",
        )
        cls.clin_dept_a = Department.objects.create(
            hospital=cls.hospital_a, name="Clinical A", department_type=DepartmentType.CLINICAL
        )

        cls.doc_user_a = User.objects.create_user(email="doc.hist@a.org", password="Password123!")
        cls.doc_emp_a = Employee.objects.create(
            user=cls.doc_user_a,
            hospital=cls.hospital_a,
            department=cls.clin_dept_a,
            employee_id="DOC-HIST-A",
            designation="Doctor",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.doc_user_b = User.objects.create_user(email="doc.hist@b.org", password="Password123!")
        cls.doc_emp_b = Employee.objects.create(
            user=cls.doc_user_b,
            hospital=cls.hospital_b,
            employee_id="DOC-HIST-B",
            designation="Doctor B",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        cls.doc_dept_a = DoctorDepartment.objects.create(hospital=cls.hospital_a, name="Medicine")
        cls.doctor_a = Doctor.objects.create(
            hospital=cls.hospital_a,
            department=cls.doc_dept_a,
            employee=cls.doc_emp_a,
            doctor_code="D-HIST-A",
            first_name="Dr",
            last_name="History",
            consultation_fee=Decimal("500.00"),
        )

        cls.patient_a = Patient.objects.create(
            hospital=cls.hospital_a,
            patient_number="PAT-HIST-A",
            first_name="Sadia",
            last_name="Akter",
            gender="female",
            phone="01755000010",
        )

        # Visit 1 with consultation, diagnosis, prescription, visit-linked diagnostic order + result + report
        cls.visit1 = PatientVisit.objects.create(
            hospital=cls.hospital_a,
            patient=cls.patient_a,
            visit_number="VIS-HIST-1",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now() - datetime.timedelta(days=5),
            status=PatientVisit.Status.COMPLETED,
        )
        cls.cons1 = Consultation.objects.create(
            hospital=cls.hospital_a,
            doctor=cls.doctor_a,
            patient_visit=cls.visit1,
            complaints="Fever",
            advice="Hydration",
            status=Consultation.Status.COMPLETED,
        )
        Diagnosis.objects.create(
            hospital=cls.hospital_a,
            consultation=cls.cons1,
            diagnosis_name="Viral Fever",
            diagnosis_type=Diagnosis.DiagnosisType.PRIMARY,
        )
        mcat = MedicineCategory.objects.create(hospital=cls.hospital_a, name="Analgesics")
        mfg = Manufacturer.objects.create(hospital=cls.hospital_a, name="Square")
        med = Medicine.objects.create(
            hospital=cls.hospital_a,
            category=mcat,
            manufacturer=mfg,
            medicine_code="MED-HIST-1",
            name="Napa",
            generic_name="Paracetamol",
            medicine_type=Medicine.MedicineType.TABLET,
            strength="500mg",
            purchase_price=Decimal("5.00"),
            selling_price=Decimal("10.00"),
            reorder_level=5,
        )
        rx1 = Prescription.objects.create(hospital=cls.hospital_a, consultation=cls.cons1, notes="After meal")
        PrescriptionItem.objects.create(
            hospital=cls.hospital_a,
            prescription=rx1,
            medicine_id=med.id,
            dosage="500mg",
            frequency="TID",
            duration_days=3,
            quantity=9,
        )

        cat = TestCategory.objects.create(hospital_id=cls.hospital_a.id, name="Hematology")
        test_cbc = DiagnosticTest.objects.create(
            hospital_id=cls.hospital_a.id,
            category=cat,
            test_code="CBC-HIST",
            name="Complete Blood Count",
            price=Decimal("400.00"),
            turnaround_hours=4,
        )
        cls.visit_order = TestOrder.objects.create(
            hospital_id=cls.hospital_a.id,
            patient=cls.patient_a,
            patient_visit=cls.visit1,
            source_type=TestOrder.SourceType.INTERNAL_PRESCRIPTION,
            internal_prescription=rx1,
            status=TestOrder.Status.COMPLETED,
        )
        order_item = TestOrderItem.objects.create(
            hospital_id=cls.hospital_a.id,
            test_order=cls.visit_order,
            diagnostic_test=test_cbc,
            price_at_order=Decimal("400.00"),
            status=TestOrderItem.Status.COMPLETED,
        )
        TestResult.objects.create(
            hospital_id=cls.hospital_a.id,
            test_order_item=order_item,
            parameter_name="Hemoglobin",
            result_value="13.5",
            unit="g/dL",
            reference_range="12.0-16.0",
            flag="normal",
        )
        DiagnosticReport.objects.create(
            hospital_id=cls.hospital_a.id,
            test_order=cls.visit_order,
            report_number="REP-HIST-001",
            summary="Normal CBC",
            status=DiagnosticReport.Status.VERIFIED,
        )

        # Visit 2 (follow-up without diagnostic orders)
        cls.visit2 = PatientVisit.objects.create(
            hospital=cls.hospital_a,
            patient=cls.patient_a,
            visit_number="VIS-HIST-2",
            visit_type=PatientVisit.VisitType.FOLLOW_UP,
            visit_date=timezone.now(),
            status=PatientVisit.Status.REGISTERED,
        )

        # Standalone external diagnostic order (patient_visit=None)
        cls.standalone_order = TestOrder.objects.create(
            hospital_id=cls.hospital_a.id,
            patient=cls.patient_a,
            patient_visit=None,
            source_type=TestOrder.SourceType.EXTERNAL_PRESCRIPTION,
            external_doctor_name="Dr. External",
            status=TestOrder.Status.PENDING,
        )

    def setUp(self):
        self.client = APIClient()

    def test_complete_same_hospital_history_and_no_duplicate_diagnostic_orders(self):
        self.client.force_authenticate(user=self.doc_user_a)
        res = self.client.get(
            f"/api/patients/{self.patient_a.id}/history/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

        self.assertEqual(res.data["patient"]["id"], str(self.patient_a.id))
        self.assertEqual(len(res.data["visits"]), 2)

        # Visits ordered newest first: visit2 then visit1
        v2_data, v1_data = res.data["visits"]
        self.assertEqual(v2_data["id"], str(self.visit2.id))
        self.assertEqual(v2_data["diagnostic_orders"], [])

        self.assertEqual(v1_data["id"], str(self.visit1.id))
        self.assertEqual(len(v1_data["consultations"]), 1)
        cons_data = v1_data["consultations"][0]
        self.assertEqual(cons_data["diagnoses"][0]["diagnosis_name"], "Viral Fever")
        self.assertEqual(len(cons_data["prescriptions"]), 1)
        self.assertEqual(len(cons_data["prescriptions"][0]["items"]), 1)

        # Visit-linked diagnostic order appears once under visit1 with results & report
        self.assertEqual(len(v1_data["diagnostic_orders"]), 1)
        ord_data = v1_data["diagnostic_orders"][0]
        self.assertEqual(ord_data["id"], str(self.visit_order.id))
        self.assertEqual(ord_data["items"][0]["results"][0]["parameter_name"], "Hemoglobin")
        self.assertEqual(ord_data["diagnostic_report"]["report_number"], "REP-HIST-001")

        # Standalone diagnostic order appears only in standalone_diagnostic_orders
        self.assertEqual(len(res.data["standalone_diagnostic_orders"]), 1)
        self.assertEqual(res.data["standalone_diagnostic_orders"][0]["id"], str(self.standalone_order.id))

    def test_cross_hospital_patient_history_isolated(self):
        self.client.force_authenticate(user=self.doc_user_b)

        # Spoofing Hospital A header -> 403
        self.assertEqual(
            self.client.get(
                f"/api/patients/{self.patient_a.id}/history/",
                HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Using Hospital B header -> 404 (not in Hospital B)
        self.assertEqual(
            self.client.get(
                f"/api/patients/{self.patient_a.id}/history/",
                HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
