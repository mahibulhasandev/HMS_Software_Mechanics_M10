from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.core.models import (
    ApprovalStatus,
    DepartmentType,
    Employee,
    EmployeeRole,
    EmploymentStatus,
)
from apps.hospitals.models import Hospital
from apps.patients.models import Patient, PatientVisit
from apps.workflow.models import WorkflowEvent, WorkflowInstance, WorkflowTask, WorkflowTransition
from apps.workflow.services import WorkflowOrchestrator

User = get_user_model()


class ManagementWorkflowHTTPAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-WF-API-A",
            name="Workflow API Hospital A",
            address="Dhaka",
            phone="01744000001",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-WF-API-B",
            name="Workflow API Hospital B",
            address="Sylhet",
            phone="01744000002",
        )

        cls.admin_user_a = User.objects.create_user(email="admin.wfapi@a.org", password="Password123!")
        cls.admin_emp_a = Employee.objects.create(
            user=cls.admin_user_a,
            hospital=cls.hospital_a,
            employee_id="ADM-WF-A",
            designation="Hospital Admin",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.doc_user_a = User.objects.create_user(email="doc.wfapi@a.org", password="Password123!")
        cls.doc_emp_a = Employee.objects.create(
            user=cls.doc_user_a,
            hospital=cls.hospital_a,
            employee_id="DOC-WF-A",
            designation="Doctor",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.admin_user_b = User.objects.create_user(email="admin.wfapi@b.org", password="Password123!")
        cls.admin_emp_b = Employee.objects.create(
            user=cls.admin_user_b,
            hospital=cls.hospital_b,
            employee_id="ADM-WF-B",
            designation="Hospital Admin B",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        cls.patient_a = Patient.objects.create(
            hospital=cls.hospital_a,
            patient_number="PAT-WF-API-A",
            first_name="Wf",
            last_name="Patient",
            gender="male",
            phone="01744000010",
        )

    def setUp(self):
        self.client = APIClient()

    def _create_visit_with_workflow(self, suffix="1"):
        visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number=f"VIS-WF-API-{suffix}",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        wf = WorkflowOrchestrator.ensure_workflow_for_visit(visit)
        return visit, wf

    def test_get_visit_workflow_permissions_and_isolation(self):
        visit, wf = self._create_visit_with_workflow("get")
        WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type=DepartmentType.CLINICAL,
            task_type=WorkflowTask.TaskType.CONSULTATION,
            idempotency_key=f"cons:{visit.id}",
            title="Consultation",
            is_required=True,
            initial_status=WorkflowTask.Status.READY,
        )

        # Unauthenticated denied
        self.assertIn(
            self.client.get(
                f"/api/workflow/visits/{visit.id}/",
                HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
            ).status_code,
            (401, 403),
        )

        # Cross-hospital admin denied
        self.client.force_authenticate(user=self.admin_user_b)
        self.assertEqual(
            self.client.get(
                f"/api/workflow/visits/{visit.id}/",
                HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Same-hospital staff can read workflow + tasks
        self.client.force_authenticate(user=self.doc_user_a)
        res = self.client.get(
            f"/api/workflow/visits/{visit.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["id"], str(wf.id))
        self.assertEqual(len(res.data["tasks"]), 1)

    def test_management_unblock_task_and_audit(self):
        visit, wf = self._create_visit_with_workflow("unblock")
        task, _ = WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type=DepartmentType.DIAGNOSTIC,
            task_type=WorkflowTask.TaskType.DIAGNOSTIC_ORDER,
            idempotency_key=f"diag:{visit.id}",
            title="Diagnostic",
            is_required=True,
            initial_status=WorkflowTask.Status.BLOCKED,
        )
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        # Non-admin staff rejected
        self.client.force_authenticate(user=self.doc_user_a)
        self.assertEqual(
            self.client.post(
                f"/api/workflow/tasks/{task.id}/unblock/",
                {"reason": "Doctor attempt"},
                format="json",
                **headers,
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Hospital Admin without reason rejected
        self.client.force_authenticate(user=self.admin_user_a)
        self.assertEqual(
            self.client.post(
                f"/api/workflow/tasks/{task.id}/unblock/",
                {"reason": "   "},
                format="json",
                **headers,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Hospital Admin with valid reason unblocks & audits
        res = self.client.post(
            f"/api/workflow/tasks/{task.id}/unblock/",
            {"reason": "Manual lab clearance approved"},
            format="json",
            **headers,
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data["status"], WorkflowTask.Status.READY)
        self.assertTrue(res.data["override_approved"])
        self.assertTrue(
            WorkflowTransition.objects.filter(
                task=task,
                is_override=True,
                to_status=WorkflowTask.Status.READY,
                reason="Manual lab clearance approved",
            ).exists()
        )

    def test_management_force_complete_workflow_and_audit(self):
        visit, wf = self._create_visit_with_workflow("force")
        WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type=DepartmentType.ACCOUNTING,
            task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT,
            idempotency_key=f"billing_settlement:{visit.id}",
            title="Billing Settlement",
            is_required=True,
            initial_status=WorkflowTask.Status.READY,
        )
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        self.client.force_authenticate(user=self.doc_user_a)
        self.assertEqual(
            self.client.post(
                f"/api/workflow/workflows/{wf.id}/force-complete/",
                {"reason": "Unauthorized"},
                format="json",
                **headers,
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.client.force_authenticate(user=self.admin_user_a)
        res = self.client.post(
            f"/api/workflow/workflows/{wf.id}/force-complete/",
            {"reason": "Executive administrative closure"},
            format="json",
            **headers,
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data["status"], WorkflowInstance.Status.COMPLETED)
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.COMPLETED)
        self.assertTrue(
            WorkflowTransition.objects.filter(
                workflow=wf,
                is_override=True,
                to_status=WorkflowInstance.Status.COMPLETED,
                reason="Executive administrative closure",
            ).exists()
        )

    def test_management_retry_failed_event(self):
        visit, wf = self._create_visit_with_workflow("retry")
        WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type=DepartmentType.ACCOUNTING,
            task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT,
            idempotency_key=f"billing_settlement:{visit.id}",
            title="Billing Settlement",
            is_required=True,
            initial_status=WorkflowTask.Status.READY,
        )
        evt = WorkflowEvent.objects.create(
            hospital=self.hospital_a,
            workflow=wf,
            event_type="accounting.payment_recorded",
            idempotency_key=f"accounting.payment_recorded:retry-{visit.id}",
            source_department=DepartmentType.ACCOUNTING,
            payload={"patient_visit_id": str(visit.id), "is_visit_settled": True},
            status=WorkflowEvent.Status.FAILED,
            attempts=1,
            last_error="Transient failure",
        )
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        self.client.force_authenticate(user=self.doc_user_a)
        self.assertEqual(
            self.client.post(f"/api/workflow/events/{evt.id}/retry/", **headers).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.client.force_authenticate(user=self.admin_user_a)
        res = self.client.post(f"/api/workflow/events/{evt.id}/retry/", **headers)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data["status"], WorkflowEvent.Status.PROCESSED)
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.COMPLETED)

    def test_management_reporting_summary_and_failed_events(self):
        import datetime
        from decimal import Decimal
        from apps.clinic.models import Appointment
        from apps.doctors.models import Doctor, DoctorDepartment

        doc_dept_a = DoctorDepartment.objects.create(hospital=self.hospital_a, name="Med Rep A")
        doctor_a = Doctor.objects.create(
            hospital=self.hospital_a,
            department=doc_dept_a,
            employee=self.doc_emp_a,
            doctor_code="D-REP-A",
            first_name="Dr",
            last_name="Rep",
            consultation_fee=Decimal("400.00"),
        )
        today = timezone.localdate()
        tomorrow = today + datetime.timedelta(days=1)

        # Hospital A data
        Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=doctor_a,
            patient=self.patient_a,
            appointment_date=today,
            appointment_time=datetime.time(9, 0),
            status=Appointment.Status.CHECKED_IN,
        )
        Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=doctor_a,
            patient=self.patient_a,
            appointment_date=today,
            appointment_time=datetime.time(10, 0),
            status=Appointment.Status.CONFIRMED,
        )
        Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=doctor_a,
            patient=self.patient_a,
            appointment_date=tomorrow,
            appointment_time=datetime.time(11, 0),
            status=Appointment.Status.PENDING,
        )

        visit_a, wf_a = self._create_visit_with_workflow("rep-a")
        WorkflowOrchestrator.create_task(
            workflow=wf_a,
            department_type=DepartmentType.CLINICAL,
            task_type=WorkflowTask.TaskType.CONSULTATION,
            idempotency_key=f"rep-cons:{visit_a.id}",
            title="Consultation",
            is_required=True,
            initial_status=WorkflowTask.Status.IN_PROGRESS,
        )
        WorkflowOrchestrator.create_task(
            workflow=wf_a,
            department_type=DepartmentType.ACCOUNTING,
            task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT,
            idempotency_key=f"rep-bill:{visit_a.id}",
            title="Billing",
            is_required=True,
            initial_status=WorkflowTask.Status.BLOCKED,
        )
        evt_a = WorkflowEvent.objects.create(
            hospital=self.hospital_a,
            workflow=wf_a,
            event_type="accounting.payment_recorded",
            idempotency_key=f"rep-fail:{visit_a.id}",
            source_department=DepartmentType.ACCOUNTING,
            status=WorkflowEvent.Status.FAILED,
            attempts=1,
            last_error="Failed A",
        )

        # Hospital B data (must never leak into Hospital A report)
        patient_b = Patient.objects.create(
            hospital=self.hospital_b,
            patient_number="PAT-WF-API-B",
            first_name="B",
            last_name="Pat",
            gender="female",
            phone="01744000099",
        )
        visit_b = PatientVisit.objects.create(
            hospital=self.hospital_b,
            patient=patient_b,
            visit_number="VIS-WF-API-B",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        wf_b = WorkflowOrchestrator.ensure_workflow_for_visit(visit_b)
        WorkflowEvent.objects.create(
            hospital=self.hospital_b,
            workflow=wf_b,
            event_type="accounting.payment_recorded",
            idempotency_key=f"rep-fail:{visit_b.id}",
            source_department=DepartmentType.ACCOUNTING,
            status=WorkflowEvent.Status.FAILED,
            attempts=1,
            last_error="Failed B",
        )

        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        # Non-admin staff & cross-hospital admin rejected
        self.client.force_authenticate(user=self.doc_user_a)
        self.assertEqual(
            self.client.get("/api/workflow/reports/summary/", **headers).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get("/api/workflow/reports/failed-events/", **headers).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.client.force_authenticate(user=self.admin_user_b)
        self.assertEqual(
            self.client.get("/api/workflow/reports/summary/", **headers).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Invalid date format rejected
        self.client.force_authenticate(user=self.admin_user_a)
        self.assertEqual(
            self.client.get("/api/workflow/reports/summary/?date=invalid-date", **headers).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Valid summary for today
        sum_res = self.client.get("/api/workflow/reports/summary/", **headers)
        self.assertEqual(sum_res.status_code, status.HTTP_200_OK, sum_res.data)
        self.assertEqual(sum_res.data["patients"]["total"], 1)
        self.assertEqual(sum_res.data["appointments_today"]["total"], 2)
        self.assertEqual(sum_res.data["appointments_today"]["checked_in"], 1)
        self.assertEqual(sum_res.data["appointments_today"]["confirmed"], 1)
        self.assertEqual(sum_res.data["patient_visits"]["active"], 1)
        self.assertEqual(sum_res.data["patient_visits"]["in_progress"], 1)
        self.assertEqual(sum_res.data["workflow_tasks"]["in_progress"], 1)
        self.assertEqual(sum_res.data["workflow_tasks"]["blocked"], 1)
        self.assertEqual(sum_res.data["failed_events_count"], 1)
        depts = {d["department_type"]: d for d in sum_res.data["workflow_tasks"]["by_department"]}
        self.assertEqual(depts["clinical"]["in_progress"], 1)
        self.assertEqual(depts["accounting"]["blocked"], 1)

        # Optional date=YYYY-MM-DD filters appointments without double-counting
        tom_res = self.client.get(f"/api/workflow/reports/summary/?date={tomorrow.isoformat()}", **headers)
        self.assertEqual(tom_res.status_code, status.HTTP_200_OK)
        self.assertEqual(tom_res.data["appointments_today"]["total"], 1)
        self.assertEqual(tom_res.data["appointments_today"]["pending"], 1)

        # Failed events list returns only Hospital A's failed event
        fail_res = self.client.get("/api/workflow/reports/failed-events/", **headers)
        self.assertEqual(fail_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(fail_res.data), 1)
        self.assertEqual(fail_res.data[0]["id"], str(evt_a.id))

    def test_l4_1_retry_unsupported_event_returns_400_and_remains_failed(self):
        visit, wf = self._create_visit_with_workflow("retry-unsup")
        evt = WorkflowEvent.objects.create(
            hospital=self.hospital_a,
            workflow=wf,
            event_type="consultation.completed",
            idempotency_key=f"consultation.completed:unsup-{visit.id}",
            source_department=DepartmentType.CLINICAL,
            payload={"patient_visit_id": str(visit.id)},
            status=WorkflowEvent.Status.FAILED,
            attempts=1,
            last_error="Upstream error",
        )
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        self.client.force_authenticate(user=self.admin_user_a)
        res = self.client.post(f"/api/workflow/events/{evt.id}/retry/", **headers)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.data)
        evt.refresh_from_db()
        self.assertEqual(evt.status, WorkflowEvent.Status.FAILED)

    def test_l4_1_cancel_visit_blocks_in_progress_consultation_and_sets_cancelled_at(self):
        from decimal import Decimal
        from django.core.exceptions import ValidationError as DjangoValidationError
        from apps.clinic.models import Consultation
        from apps.doctors.models import Doctor, DoctorDepartment

        doc_dept = DoctorDepartment.objects.create(hospital=self.hospital_a, name="Canc Dept")
        doctor = Doctor.objects.create(
            hospital=self.hospital_a,
            department=doc_dept,
            employee=self.doc_emp_a,
            doctor_code="D-CANC-L41",
            first_name="Dr",
            last_name="Canc",
            consultation_fee=Decimal("300.00"),
        )
        visit_ip, wf_ip = self._create_visit_with_workflow("canc-ip")
        Consultation.objects.create(
            hospital=self.hospital_a,
            doctor=doctor,
            patient_visit=visit_ip,
            status=Consultation.Status.IN_PROGRESS,
        )
        with self.assertRaises(DjangoValidationError):
            WorkflowOrchestrator.cancel_visit(
                visit_ip.id,
                actor_user=self.admin_user_a,
                actor_employee=self.admin_emp_a,
                reason="Should fail while in progress",
            )
        visit_ip.refresh_from_db()
        wf_ip.refresh_from_db()
        self.assertNotEqual(visit_ip.status, PatientVisit.Status.CANCELLED)
        self.assertIsNone(wf_ip.cancelled_at)

        # Cancellable visit sets workflow.cancelled_at and exposes it in API response
        visit_ok, wf_ok = self._create_visit_with_workflow("canc-ok")
        WorkflowOrchestrator.cancel_visit(
            visit_ok.id,
            actor_user=self.admin_user_a,
            actor_employee=self.admin_emp_a,
            reason="Patient left before consult",
        )
        wf_ok.refresh_from_db()
        self.assertEqual(wf_ok.status, WorkflowInstance.Status.CANCELLED)
        self.assertIsNotNone(wf_ok.cancelled_at)

        self.client.force_authenticate(user=self.admin_user_a)
        detail = self.client.get(
            f"/api/workflow/visits/{visit_ok.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(detail.status_code, status.HTTP_200_OK, detail.data)
        self.assertIsNotNone(detail.data["cancelled_at"])
