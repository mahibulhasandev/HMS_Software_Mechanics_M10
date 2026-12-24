import datetime
import threading
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient

from apps.clinic.models import Appointment, Consultation, Diagnosis, Prescription, PrescriptionItem
from apps.core.models import (
    ApprovalStatus,
    DepartmentType,
    Employee,
    EmployeeRole,
    EmploymentStatus,
)
from apps.diagnostic.models import DiagnosticTest, TestCategory, TestOrder, TestOrderItem
from apps.diagnostic.services import sync_test_order_status
from apps.doctors.models import Doctor, DoctorDepartment
from apps.hospitals.models import Hospital
from apps.patients.models import Patient, PatientVisit
from apps.pharmacy.models import Manufacturer, Medicine, MedicineBatch, MedicineCategory, Supplier
from apps.workflow.models import WorkflowInstance, WorkflowTask
from apps.workflow.services import WorkflowOrchestrator

User = get_user_model()


class Phase2BDepartmentIntegrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-P2B-A",
            name="Phase 2B Hospital A",
            address="Dhaka",
            phone="01750000001",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-P2B-B",
            name="Phase 2B Hospital B",
            address="Sylhet",
            phone="01750000002",
        )

        # Users & Employees in Hospital A
        cls.rec_user = User.objects.create_user(email="rec.p2b@a.org", password="Password123!")
        cls.rec_emp = Employee.objects.create(
            user=cls.rec_user, hospital=cls.hospital_a, employee_id="REC-P2B",
            designation="Receptionist", role=EmployeeRole.RECEPTIONIST,
            approval_status=ApprovalStatus.APPROVED, employment_status=EmploymentStatus.ACTIVE,
        )

        cls.nurse_user = User.objects.create_user(email="nurse.p2b@a.org", password="Password123!")
        cls.nurse_emp = Employee.objects.create(
            user=cls.nurse_user, hospital=cls.hospital_a, employee_id="NUR-P2B",
            designation="Nurse", role=EmployeeRole.NURSE,
            approval_status=ApprovalStatus.APPROVED, employment_status=EmploymentStatus.ACTIVE,
        )

        cls.doc1_user = User.objects.create_user(email="doc1.p2b@a.org", password="Password123!")
        cls.doc1_emp = Employee.objects.create(
            user=cls.doc1_user, hospital=cls.hospital_a, employee_id="DOC1-P2B",
            designation="Physician", role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED, employment_status=EmploymentStatus.ACTIVE,
        )
        cls.doc2_user = User.objects.create_user(email="doc2.p2b@a.org", password="Password123!")
        cls.doc2_emp = Employee.objects.create(
            user=cls.doc2_user, hospital=cls.hospital_a, employee_id="DOC2-P2B",
            designation="Surgeon", role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED, employment_status=EmploymentStatus.ACTIVE,
        )

        cls.pharm_user = User.objects.create_user(email="pharm.p2b@a.org", password="Password123!")
        cls.pharm_emp = Employee.objects.create(
            user=cls.pharm_user, hospital=cls.hospital_a, employee_id="PHM-P2B",
            designation="Pharmacist", role=EmployeeRole.PHARMACIST,
            approval_status=ApprovalStatus.APPROVED, employment_status=EmploymentStatus.ACTIVE,
        )

        cls.tech_user = User.objects.create_user(email="tech.p2b@a.org", password="Password123!")
        cls.tech_emp = Employee.objects.create(
            user=cls.tech_user, hospital=cls.hospital_a, employee_id="LAB-P2B",
            designation="Lab Tech", role=EmployeeRole.LAB_TECHNICIAN,
            approval_status=ApprovalStatus.APPROVED, employment_status=EmploymentStatus.ACTIVE,
        )

        cls.dept = DoctorDepartment.objects.create(hospital=cls.hospital_a, name="Medicine")
        cls.doc1 = Doctor.objects.create(
            hospital=cls.hospital_a, department=cls.dept, employee=cls.doc1_emp,
            doctor_code="D1-P2B", first_name="Doc", last_name="One",
            gender=Doctor.Gender.MALE, phone="+8801750000011", status=Doctor.Status.ACTIVE,
        )
        cls.doc2 = Doctor.objects.create(
            hospital=cls.hospital_a, department=cls.dept, employee=cls.doc2_emp,
            doctor_code="D2-P2B", first_name="Doc", last_name="Two",
            gender=Doctor.Gender.FEMALE, phone="+8801750000012", status=Doctor.Status.ACTIVE,
        )

        cls.patient = Patient.objects.create(
            hospital=cls.hospital_a, patient_number="PAT-P2B-01",
            first_name="Rahim", last_name="Miah", gender="male", phone="01750000020",
        )

        # Pharmacy catalog
        cls.med_cat = MedicineCategory.objects.create(hospital=cls.hospital_a, name="Analgesics")
        cls.med_mfg = Manufacturer.objects.create(hospital=cls.hospital_a, name="Square")
        cls.med_sup = Supplier.objects.create(hospital=cls.hospital_a, name="MedSupp", phone="+8801750000030")
        cls.medicine = Medicine.objects.create(
            hospital=cls.hospital_a, category=cls.med_cat, manufacturer=cls.med_mfg,
            medicine_code="MED-P2B-1", name="Napa 500", generic_name="Paracetamol",
            medicine_type=Medicine.MedicineType.TABLET, strength="500mg",
            purchase_price=Decimal("1.00"), selling_price=Decimal("2.00"),
            reorder_level=10, is_active=True,
        )
        cls.batch = MedicineBatch.objects.create(
            hospital=cls.hospital_a, medicine=cls.medicine, supplier=cls.med_sup,
            batch_number="BAT-P2B-1",
            expiry_date=timezone.localdate() + datetime.timedelta(days=365),
            quantity_received=100, quantity_available=100,
            purchase_price=Decimal("1.00"), selling_price=Decimal("2.00"),
        )

        # Diagnostic catalog
        cls.diag_cat = TestCategory.objects.create(hospital_id=cls.hospital_a.id, name="Pathology")
        cls.diag_test = DiagnosticTest.objects.create(
            hospital_id=cls.hospital_a.id, category=cls.diag_cat,
            name="CBC", test_code="CBC-P2B", price=Decimal("300.00"), turnaround_hours=4,
        )

    def setUp(self):
        self.client = APIClient()

    def test_checkin_doctor_queue_and_duplicate_checkin_idempotency(self):
        appt = Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=self.doc1,
            patient=self.patient,
            appointment_date=timezone.localdate(),
            appointment_time=datetime.time(10, 0),
            status=Appointment.Status.CONFIRMED,
        )

        self.client.force_authenticate(user=self.rec_user)
        res1 = self.client.post(
            f"/api/clinic/appointments/{appt.id}/check-in/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        visit_id = res1.data["patient_visit"]["id"]

        # Duplicate check-in does not duplicate workflow or task
        res2 = self.client.post(
            f"/api/clinic/appointments/{appt.id}/check-in/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.assertEqual(WorkflowInstance.objects.filter(patient_visit_id=visit_id).count(), 1)
        self.assertEqual(WorkflowTask.objects.filter(patient_visit_id=visit_id).count(), 1)

        task = WorkflowTask.objects.get(patient_visit_id=visit_id)
        self.assertEqual(task.status, WorkflowTask.Status.READY)
        self.assertEqual(task.assigned_employee_id, self.doc1_emp.id)

        # Assigned Doctor sees patient in queue; other Doctor does not; Receptionist & cross-hospital rejected
        self.client.force_authenticate(user=self.doc1_user)
        q1 = self.client.get("/api/clinic/doctor-queue/", HTTP_X_HOSPITAL_ID=str(self.hospital_a.id))
        self.assertEqual(q1.status_code, status.HTTP_200_OK)
        self.assertEqual(len(q1.data), 1)
        self.assertEqual(q1.data[0]["patient_visit_id"], visit_id)
        self.assertEqual(q1.data[0]["workflow_task_status"], WorkflowTask.Status.READY)

        self.client.force_authenticate(user=self.doc2_user)
        q2 = self.client.get("/api/clinic/doctor-queue/", HTTP_X_HOSPITAL_ID=str(self.hospital_a.id))
        self.assertEqual(q2.status_code, status.HTTP_200_OK)
        self.assertEqual(len(q2.data), 0)

        self.client.force_authenticate(user=self.rec_user)
        q_rec = self.client.get("/api/clinic/doctor-queue/", HTTP_X_HOSPITAL_ID=str(self.hospital_a.id))
        self.assertEqual(q_rec.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.doc1_user)
        q_cross = self.client.get("/api/clinic/doctor-queue/", HTTP_X_HOSPITAL_ID=str(self.hospital_b.id))
        self.assertEqual(q_cross.status_code, status.HTTP_403_FORBIDDEN)

    def test_walk_in_visit_creates_unassigned_workflow_task(self):
        self.client.force_authenticate(user=self.rec_user)
        res = self.client.post(
            "/api/patient-visits/",
            {
                "hospital": str(self.hospital_a.id),
                "patient": str(self.patient.id),
                "visit_type": "opd",
                "visit_date": timezone.now().isoformat(),
                "status": "registered",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        visit_id = res.data["id"]

        wf = WorkflowInstance.objects.get(patient_visit_id=visit_id)
        task = WorkflowTask.objects.get(workflow=wf)
        self.assertIsNone(task.assigned_employee)
        self.assertEqual(task.status, WorkflowTask.Status.READY)

        # Nurse sees unassigned walk-in; Doctor 1 does not see unassigned walk-in
        self.client.force_authenticate(user=self.nurse_user)
        q_nurse = self.client.get("/api/clinic/doctor-queue/?unassigned=true", HTTP_X_HOSPITAL_ID=str(self.hospital_a.id))
        self.assertEqual(q_nurse.status_code, status.HTTP_200_OK)
        self.assertTrue(any(r["patient_visit_id"] == visit_id for r in q_nurse.data))

        self.client.force_authenticate(user=self.doc1_user)
        q_doc = self.client.get("/api/clinic/doctor-queue/", HTTP_X_HOSPITAL_ID=str(self.hospital_a.id))
        self.assertFalse(any(r["patient_visit_id"] == visit_id for r in q_doc.data))

    def test_full_patient_journey_parallel_pharmacy_and_diagnostic_to_visit_completion(self):
        # 1. Appointment + Check-in
        appt = Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=self.doc1,
            patient=self.patient,
            appointment_date=timezone.localdate(),
            appointment_time=datetime.time(11, 0),
            status=Appointment.Status.CONFIRMED,
        )
        self.client.force_authenticate(user=self.rec_user)
        chk = self.client.post(
            f"/api/clinic/appointments/{appt.id}/check-in/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(chk.status_code, status.HTTP_200_OK)
        visit_id = chk.data["patient_visit"]["id"]

        # 2. Doctor starts Consultation -> task becomes IN_PROGRESS
        self.client.force_authenticate(user=self.doc1_user)
        cons_res = self.client.post(
            "/api/clinic/consultations/",
            {
                "hospital": str(self.hospital_a.id),
                "doctor": str(self.doc1.id),
                "patient_visit": visit_id,
                "appointment": str(appt.id),
                "complaints": "High fever",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(cons_res.status_code, status.HTTP_201_CREATED, cons_res.data)
        cons_id = cons_res.data["id"]

        consult_task = WorkflowTask.objects.get(
            patient_visit_id=visit_id,
            task_type=WorkflowTask.TaskType.CONSULTATION,
        )
        self.assertEqual(consult_task.status, WorkflowTask.Status.IN_PROGRESS)
        self.assertEqual(str(consult_task.reference_id), cons_id)

        # 3. Diagnosis + Prescription + Diagnostic TestOrder
        Diagnosis.objects.create(
            hospital=self.hospital_a,
            consultation_id=cons_id,
            diagnosis_name="Viral Fever",
            diagnosis_type=Diagnosis.DiagnosisType.PRIMARY,
        )
        rx = Prescription.objects.create(hospital=self.hospital_a, consultation_id=cons_id)
        rx_item = PrescriptionItem.objects.create(
            hospital=self.hospital_a,
            prescription=rx,
            medicine_id=self.medicine.id,
            dosage="500mg",
            frequency="TID",
            duration_days=3,
            quantity=10,
        )

        self.client.force_authenticate(user=self.tech_user)
        order_res = self.client.post(
            "/api/diagnostic/test-orders/",
            {
                "hospital_id": str(self.hospital_a.id),
                "patient": str(self.patient.id),
                "patient_visit": visit_id,
                "source_type": TestOrder.SourceType.INTERNAL_PRESCRIPTION,
                "internal_prescription": str(rx.id),
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(order_res.status_code, status.HTTP_201_CREATED, order_res.data)
        order_id = order_res.data["id"]
        order_item = TestOrderItem.objects.create(
            hospital_id=self.hospital_a.id,
            test_order_id=order_id,
            diagnostic_test=self.diag_test,
            price_at_order=self.diag_test.price,
        )

        # 4. Doctor completes Consultation -> creates Pharmacy task & ensures Diagnostic task; visit stays IN_PROGRESS
        self.client.force_authenticate(user=self.doc1_user)
        comp_res = self.client.post(
            f"/api/clinic/consultations/{cons_id}/complete/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(comp_res.status_code, status.HTTP_200_OK)

        visit = PatientVisit.objects.get(pk=visit_id)
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)
        consult_task.refresh_from_db()
        self.assertEqual(consult_task.status, WorkflowTask.Status.COMPLETED)

        pharm_task = WorkflowTask.objects.get(
            patient_visit_id=visit_id,
            task_type=WorkflowTask.TaskType.PHARMACY_DISPENSE,
        )
        diag_task = WorkflowTask.objects.get(
            patient_visit_id=visit_id,
            task_type=WorkflowTask.TaskType.DIAGNOSTIC_ORDER,
        )
        self.assertEqual(pharm_task.status, WorkflowTask.Status.READY)
        self.assertEqual(diag_task.status, WorkflowTask.Status.READY)

        # 5. Pharmacy partial dispense -> task IN_PROGRESS, visit still IN_PROGRESS
        self.client.force_authenticate(user=self.pharm_user)
        p_res1 = self.client.post(
            "/api/pharmacy/prescriptions/dispense/",
            {
                "prescription_id": str(rx.id),
                "items": [{"prescription_item_id": str(rx_item.id), "batch_id": str(self.batch.id), "quantity": 4}],
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(p_res1.status_code, status.HTTP_201_CREATED, p_res1.data)
        pharm_task.refresh_from_db()
        visit.refresh_from_db()
        self.assertEqual(pharm_task.status, WorkflowTask.Status.IN_PROGRESS)
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)

        # 6. Pharmacy remaining dispense -> task COMPLETED, visit still IN_PROGRESS (waiting for Diagnostic)
        p_res2 = self.client.post(
            "/api/pharmacy/prescriptions/dispense/",
            {
                "prescription_id": str(rx.id),
                "items": [{"prescription_item_id": str(rx_item.id), "batch_id": str(self.batch.id), "quantity": 6}],
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(p_res2.status_code, status.HTTP_201_CREATED, p_res2.data)
        pharm_task.refresh_from_db()
        visit.refresh_from_db()
        self.assertEqual(pharm_task.status, WorkflowTask.Status.COMPLETED)
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)

        # 7. Diagnostic sample collection -> task IN_PROGRESS; item completed -> task COMPLETED & PatientVisit COMPLETED!
        self.client.force_authenticate(user=self.tech_user)
        col_res = self.client.post(
            f"/api/diagnostic/test-order-items/{order_item.id}/collect-sample/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(col_res.status_code, status.HTTP_200_OK)
        diag_task.refresh_from_db()
        self.assertEqual(diag_task.status, WorkflowTask.Status.IN_PROGRESS)

        order_item.status = TestOrderItem.Status.COMPLETED
        order_item.save(update_fields=["status"])
        sync_test_order_status(order_id, self.hospital_a.id)

        diag_task.refresh_from_db()
        visit.refresh_from_db()
        wf = WorkflowInstance.objects.get(patient_visit_id=visit_id)
        self.assertEqual(diag_task.status, WorkflowTask.Status.COMPLETED)
        # Required billing_settlement task keeps workflow ACTIVE and visit IN_PROGRESS
        self.assertEqual(wf.status, WorkflowInstance.Status.ACTIVE)
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)

        billing_task = WorkflowTask.objects.get(
            patient_visit_id=visit_id,
            task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT,
        )
        self.assertEqual(billing_task.status, WorkflowTask.Status.READY)
        WorkflowOrchestrator.complete_task(
            billing_task.id,
            actor_user=self.doc1_user,
            reason="Test billing settlement completion",
        )
        wf.refresh_from_db()
        visit.refresh_from_db()
        self.assertEqual(wf.status, WorkflowInstance.Status.ACTIVE)
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)

        checkout_task = WorkflowTask.objects.get(
            patient_visit_id=visit_id,
            task_type=WorkflowTask.TaskType.CLINIC_CHECKOUT,
        )
        WorkflowOrchestrator.complete_task(
            checkout_task.id,
            actor_user=self.doc1_user,
            reason="Test clinic checkout completion",
        )
        wf.refresh_from_db()
        visit.refresh_from_db()
        self.assertEqual(wf.status, WorkflowInstance.Status.COMPLETED)
        self.assertEqual(visit.status, PatientVisit.Status.COMPLETED)

    def test_diagnostic_order_cancellation_triggers_re_evaluation_and_completes_visit(self):
        visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient,
            visit_number="VIS-DIAG-CANC-P2B",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        cons = Consultation.objects.create(
            hospital=self.hospital_a,
            doctor=self.doc1,
            patient_visit=visit,
            complaints="Checkup",
        )
        self.client.force_authenticate(user=self.tech_user)
        order_res = self.client.post(
            "/api/diagnostic/test-orders/",
            {
                "hospital_id": str(self.hospital_a.id),
                "patient": str(self.patient.id),
                "patient_visit": str(visit.id),
                "source_type": TestOrder.SourceType.SELF_REQUEST,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(order_res.status_code, status.HTTP_201_CREATED)
        order_id = order_res.data["id"]

        # Complete consultation -> visit stays IN_PROGRESS because TestOrder is PENDING
        self.client.force_authenticate(user=self.doc1_user)
        comp = self.client.post(
            f"/api/clinic/consultations/{cons.id}/complete/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(comp.status_code, status.HTTP_200_OK)
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)

        # Cancel TestOrder via dedicated API -> Diagnostic task cancelled (optional) with reason
        self.client.force_authenticate(user=self.tech_user)
        canc = self.client.post(
            f"/api/diagnostic/test-orders/{order_id}/cancel/",
            {"reason": "Patient declined diagnostic test."},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(canc.status_code, status.HTTP_200_OK, canc.data)

        diag_task = WorkflowTask.objects.get(
            patient_visit=visit,
            task_type=WorkflowTask.TaskType.DIAGNOSTIC_ORDER,
        )
        visit.refresh_from_db()
        self.assertEqual(diag_task.status, WorkflowTask.Status.CANCELLED)
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)

        billing_task = WorkflowTask.objects.get(
            patient_visit=visit,
            task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT,
        )
        WorkflowOrchestrator.complete_task(
            billing_task.id,
            actor_user=self.doc1_user,
            reason="Test billing settlement completion",
        )
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)
        checkout_task = WorkflowTask.objects.get(
            patient_visit=visit,
            task_type=WorkflowTask.TaskType.CLINIC_CHECKOUT,
        )
        WorkflowOrchestrator.complete_task(
            checkout_task.id,
            actor_user=self.doc1_user,
            reason="Test clinic checkout completion",
        )
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.COMPLETED)

    def test_department_users_cannot_perform_management_overrides(self):
        visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient,
            visit_number="VIS-SEC-P2B",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        wf = WorkflowOrchestrator.ensure_workflow_for_visit(visit)
        task, _ = WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type=DepartmentType.PHARMACY,
            task_type=WorkflowTask.TaskType.PHARMACY_DISPENSE,
            idempotency_key="sec-rx-task",
        )
        for non_admin in (self.pharm_user, self.tech_user, self.doc1_user, self.rec_user):
            with self.assertRaises(PermissionDenied):
                WorkflowOrchestrator.override_cancel_task(
                    task.id,
                    actor_user=non_admin,
                    hospital_id=self.hospital_a.id,
                    reason="Unauthorized override attempt",
                )

    def test_l2_cancel_visit_preserves_completed_tasks_and_rejects_duplicate(self):
        from django.core.exceptions import ValidationError as DjangoValidationError
        from apps.workflow.models import WorkflowTransition

        visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient,
            visit_number="VIS-L2-WF-01",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        wf = WorkflowOrchestrator.ensure_workflow_for_visit(visit)
        completed_task, _ = WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type=DepartmentType.DIAGNOSTIC,
            task_type=WorkflowTask.TaskType.DIAGNOSTIC_ORDER,
            idempotency_key=f"l2-done:{visit.id}",
            is_required=False,
            initial_status=WorkflowTask.Status.READY,
        )
        WorkflowOrchestrator.complete_task(
            completed_task.id,
            actor_user=self.tech_user,
            actor_employee=self.tech_emp,
            reason="Completed before visit cancellation",
            check_completion=False,
        )
        open_task, _ = WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type=DepartmentType.CLINICAL,
            task_type=WorkflowTask.TaskType.CONSULTATION,
            idempotency_key=f"l2-open:{visit.id}",
            is_required=True,
            initial_status=WorkflowTask.Status.READY,
        )

        # Cancel visit: completed task preserved, open task cancelled, workflow cancelled
        WorkflowOrchestrator.cancel_visit(
            visit.id,
            actor_user=self.rec_user,
            actor_employee=self.rec_emp,
            reason="Patient withdrew before consultation",
        )
        visit.refresh_from_db()
        wf.refresh_from_db()
        completed_task.refresh_from_db()
        open_task.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.CANCELLED)
        self.assertEqual(visit.cancellation_reason, "Patient withdrew before consultation")
        self.assertIsNotNone(visit.cancelled_at)
        self.assertEqual(wf.status, WorkflowInstance.Status.CANCELLED)
        self.assertEqual(completed_task.status, WorkflowTask.Status.COMPLETED)
        self.assertEqual(open_task.status, WorkflowTask.Status.CANCELLED)
        self.assertTrue(
            WorkflowTransition.objects.filter(
                workflow=wf,
                task=open_task,
                to_status=WorkflowTask.Status.CANCELLED,
                reason="Patient withdrew before consultation",
            ).exists()
        )
        self.assertTrue(
            WorkflowTransition.objects.filter(
                workflow=wf,
                task__isnull=True,
                to_status=WorkflowInstance.Status.CANCELLED,
                reason="Patient withdrew before consultation",
            ).exists()
        )

        # Duplicate cancellation is rejected without creating extra transitions
        before_count = WorkflowTransition.objects.filter(workflow=wf).count()
        with self.assertRaises(DjangoValidationError):
            WorkflowOrchestrator.cancel_visit(
                visit.id,
                actor_user=self.rec_user,
                actor_employee=self.rec_emp,
                reason="Duplicate cancellation",
            )
        self.assertEqual(WorkflowTransition.objects.filter(workflow=wf).count(), before_count)


class Phase2BConcurrencyIntegrationTests(TransactionTestCase):
    available_apps = [
        "django.contrib.auth",
        "django.contrib.contenttypes",
        "django.contrib.sessions",
        "apps.core",
        "apps.hospitals",
        "apps.doctors",
        "apps.patients",
        "apps.clinic",
        "apps.diagnostic",
        "apps.pharmacy",
        "apps.workflow",
    ]
    def setUp(self):
        self.hospital = Hospital.objects.create(
            registration_number="HOSP-P2B-TX",
            name="Phase 2B TX Hospital",
            address="Dhaka",
            phone="01750000901",
        )
        self.doc_user = User.objects.create_user(email="doc.p2btx@a.org", password="Password123!")
        self.doc_emp = Employee.objects.create(
            user=self.doc_user, hospital=self.hospital, employee_id="DOC-P2BTX",
            designation="Physician", role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED, employment_status=EmploymentStatus.ACTIVE,
        )
        self.tech_user = User.objects.create_user(email="tech.p2btx@a.org", password="Password123!")
        Employee.objects.create(
            user=self.tech_user, hospital=self.hospital, employee_id="TECH-P2BTX",
            designation="Lab Tech", role=EmployeeRole.LAB_TECHNICIAN,
            approval_status=ApprovalStatus.APPROVED, employment_status=EmploymentStatus.ACTIVE,
        )
        self.dept = DoctorDepartment.objects.create(hospital=self.hospital, name="Medicine")
        self.doctor = Doctor.objects.create(
            hospital=self.hospital, department=self.dept, employee=self.doc_emp,
            doctor_code="D-P2BTX", first_name="Doc", last_name="TX",
            gender=Doctor.Gender.MALE, phone="+8801750000902", status=Doctor.Status.ACTIVE,
        )
        self.patient = Patient.objects.create(
            hospital=self.hospital, patient_number="PAT-P2BTX",
            first_name="Salma", gender="female", phone="01750000903",
        )

    def test_concurrent_consultation_completion_and_test_order_workflow_consistency(self):
        visit = PatientVisit.objects.create(
            hospital=self.hospital,
            patient=self.patient,
            visit_number="VIS-P2BTX-01",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        cons = Consultation.objects.create(
            hospital=self.hospital,
            doctor=self.doctor,
            patient_visit=visit,
            complaints="Chest pain",
        )
        WorkflowOrchestrator.ensure_workflow_for_visit(visit)

        barrier = threading.Barrier(2)

        def complete_consult():
            client = APIClient()
            client.force_authenticate(user=self.doc_user)
            try:
                barrier.wait(timeout=10)
                return client.post(
                    f"/api/clinic/consultations/{cons.id}/complete/",
                    HTTP_X_HOSPITAL_ID=str(self.hospital.id),
                )
            finally:
                connections.close_all()

        def create_order():
            client = APIClient()
            client.force_authenticate(user=self.tech_user)
            try:
                barrier.wait(timeout=10)
                return client.post(
                    "/api/diagnostic/test-orders/",
                    {
                        "hospital_id": str(self.hospital.id),
                        "patient": str(self.patient.id),
                        "patient_visit": str(visit.id),
                        "source_type": TestOrder.SourceType.SELF_REQUEST,
                    },
                    format="json",
                    HTTP_X_HOSPITAL_ID=str(self.hospital.id),
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            fut_c = executor.submit(complete_consult)
            fut_o = executor.submit(create_order)
            res_c = fut_c.result()
            res_o = fut_o.result()

        self.assertEqual(res_c.status_code, status.HTTP_200_OK)
        visit.refresh_from_db()
        wf = WorkflowInstance.objects.get(patient_visit=visit)

        if res_o.status_code == status.HTTP_201_CREATED:
            self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)
            self.assertEqual(wf.status, WorkflowInstance.Status.ACTIVE)
            self.assertEqual(
                WorkflowTask.objects.filter(
                    workflow=wf, task_type=WorkflowTask.TaskType.DIAGNOSTIC_ORDER
                ).count(),
                1,
            )
        else:
            self.assertEqual(res_o.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertEqual(visit.status, PatientVisit.Status.COMPLETED)
            self.assertEqual(wf.status, WorkflowInstance.Status.COMPLETED)
