import datetime
import threading
from concurrent.futures import ThreadPoolExecutor

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connections, transaction
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.clinic.models import Consultation, Prescription
from apps.core.models import (
    ApprovalStatus,
    DepartmentType,
    Employee,
    EmployeeRole,
    EmploymentStatus,
)
from apps.diagnostic.models import TestOrder
from apps.doctors.models import Doctor, DoctorDepartment
from apps.hospitals.models import Hospital
from apps.patients.models import Patient, PatientVisit
from apps.workflow.models import (
    WorkflowDependency,
    WorkflowEvent,
    WorkflowInstance,
    WorkflowTask,
    WorkflowTransition,
)
from apps.workflow.registry import validate_department_reference
from apps.workflow.services import DependencyService, WorkflowOrchestrator

User = get_user_model()


class WorkflowCoreUnitAndIntegrityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-WF-A",
            name="Workflow Hospital A",
            address="Dhaka",
            phone="01700000101",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-WF-B",
            name="Workflow Hospital B",
            address="Sylhet",
            phone="01700000102",
        )
        cls.admin_a_user = User.objects.create_user(
            email="admin.wf.a@example.com",
            password="Password123!",
        )
        cls.admin_a_emp = Employee.objects.create(
            user=cls.admin_a_user,
            hospital=cls.hospital_a,
            employee_id="ADM-WF-A",
            designation="Admin",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.admin_b_user = User.objects.create_user(
            email="admin.wf.b@example.com",
            password="Password123!",
        )
        cls.admin_b_emp = Employee.objects.create(
            user=cls.admin_b_user,
            hospital=cls.hospital_b,
            employee_id="ADM-WF-B",
            designation="Admin B",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.doc_a_user = User.objects.create_user(
            email="doc.wf.a@example.com",
            password="Password123!",
        )
        cls.doc_a_emp = Employee.objects.create(
            user=cls.doc_a_user,
            hospital=cls.hospital_a,
            employee_id="DOC-WF-A",
            designation="Physician",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.dept_a = DoctorDepartment.objects.create(
            hospital=cls.hospital_a,
            name="Medicine",
        )
        cls.doctor_a = Doctor.objects.create(
            hospital=cls.hospital_a,
            department=cls.dept_a,
            employee=cls.doc_a_emp,
            doctor_code="DOC-WF-01",
            first_name="Rafiq",
            last_name="Islam",
            gender=Doctor.Gender.MALE,
            phone="+8801700000103",
            status=Doctor.Status.ACTIVE,
        )
        cls.patient_a = Patient.objects.create(
            hospital=cls.hospital_a,
            patient_number="PAT-WF-A1",
            first_name="Ayesha",
            gender="female",
            phone="01700000104",
        )
        cls.patient_b = Patient.objects.create(
            hospital=cls.hospital_b,
            patient_number="PAT-WF-B1",
            first_name="Kamal",
            gender="male",
            phone="01700000105",
        )

    def _make_visit(self, hospital=None, patient=None, suffix="1", status=PatientVisit.Status.IN_PROGRESS):
        h = hospital or self.hospital_a
        p = patient or self.patient_a
        return PatientVisit.objects.create(
            hospital=h,
            patient=p,
            visit_number=f"VIS-WF-{suffix}",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=status,
        )

    def test_one_workflow_per_patient_visit_enforced(self):
        visit = self._make_visit(suffix="UNIQ-1")
        wf = WorkflowOrchestrator.ensure_workflow_for_visit(visit)
        self.assertEqual(WorkflowOrchestrator.ensure_workflow_for_visit(visit).id, wf.id)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                WorkflowInstance.objects.create(
                    hospital=self.hospital_a,
                    patient_visit=visit,
                    patient=self.patient_a,
                )

    def test_duplicate_task_prevention_for_null_and_non_null_references(self):
        visit = self._make_visit(suffix="TASK-UNIQ")
        wf = WorkflowOrchestrator.ensure_workflow_for_visit(visit)

        # Null reference_id singleton task
        t1, c1 = WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type=DepartmentType.CLINICAL,
            task_type=WorkflowTask.TaskType.CONSULTATION,
            idempotency_key=f"consultation:{visit.id}",
        )
        t2, c2 = WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type=DepartmentType.CLINICAL,
            task_type=WorkflowTask.TaskType.CONSULTATION,
            idempotency_key=f"consultation:{visit.id}",
        )
        self.assertTrue(c1)
        self.assertFalse(c2)
        self.assertEqual(t1.id, t2.id)

        # Non-null reference_id constraint check
        order = TestOrder.objects.create(
            hospital_id=self.hospital_a.id,
            patient=self.patient_a,
            patient_visit=visit,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        d1, dc1 = WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type=DepartmentType.DIAGNOSTIC,
            task_type=WorkflowTask.TaskType.DIAGNOSTIC_ORDER,
            idempotency_key=f"diagnostic_order:{order.id}",
            reference_model="diagnostic.TestOrder",
            reference_id=order.id,
        )
        self.assertTrue(dc1)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                WorkflowTask.objects.create(
                    hospital=self.hospital_a,
                    workflow=wf,
                    patient_visit=visit,
                    department_type=DepartmentType.DIAGNOSTIC,
                    task_type=WorkflowTask.TaskType.DIAGNOSTIC_ORDER,
                    idempotency_key="different-key-same-ref",
                    reference_model="diagnostic.TestOrder",
                    reference_id=order.id,
                )

    def test_reference_registry_cross_hospital_and_cross_visit_validation(self):
        visit_a = self._make_visit(suffix="REG-A")
        visit_a2 = self._make_visit(suffix="REG-A2")
        visit_b = self._make_visit(hospital=self.hospital_b, patient=self.patient_b, suffix="REG-B")

        consultation_a = Consultation.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor_a,
            patient_visit=visit_a,
            complaints="Fever",
        )
        prescription_a = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=consultation_a,
        )

        # Valid Prescription resolved through consultation.patient_visit_id
        resolved = validate_department_reference(
            reference_model="clinic.Prescription",
            reference_id=prescription_a.id,
            hospital_id=self.hospital_a.id,
            patient_visit_id=visit_a.id,
            department_type=DepartmentType.PHARMACY,
        )
        self.assertEqual(resolved.id, prescription_a.id)

        # Cross-visit rejected
        with self.assertRaises(ValidationError):
            validate_department_reference(
                reference_model="clinic.Prescription",
                reference_id=prescription_a.id,
                hospital_id=self.hospital_a.id,
                patient_visit_id=visit_a2.id,
                department_type=DepartmentType.PHARMACY,
            )

        # Cross-hospital rejected
        with self.assertRaises(ValidationError):
            validate_department_reference(
                reference_model="clinic.Prescription",
                reference_id=prescription_a.id,
                hospital_id=self.hospital_b.id,
                patient_visit_id=visit_b.id,
                department_type=DepartmentType.PHARMACY,
            )

        # Unsupported model rejected
        with self.assertRaises(ValidationError):
            validate_department_reference(
                reference_model="core.User",
                reference_id=self.admin_a_user.id,
                hospital_id=self.hospital_a.id,
                patient_visit_id=visit_a.id,
            )

    def test_dependency_cycle_prevention_and_runtime_enforcement(self):
        visit = self._make_visit(suffix="DEP-1")
        wf = WorkflowOrchestrator.ensure_workflow_for_visit(visit)

        t_a, _ = WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type=DepartmentType.CLINICAL,
            task_type=WorkflowTask.TaskType.CONSULTATION,
            idempotency_key="task-a",
        )
        t_b, _ = WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type=DepartmentType.PHARMACY,
            task_type=WorkflowTask.TaskType.PHARMACY_DISPENSE,
            idempotency_key="task-b",
        )
        t_c, _ = WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type=DepartmentType.DIAGNOSTIC,
            task_type=WorkflowTask.TaskType.DIAGNOSTIC_ORDER,
            idempotency_key="task-c",
        )

        # Self dependency rejected
        with self.assertRaises(ValidationError):
            DependencyService.add_dependency(workflow_id=wf.id, task_id=t_a.id, depends_on_task_id=t_a.id)

        # B -> A and C -> B succeed; B and C demoted to PENDING
        DependencyService.add_dependency(workflow_id=wf.id, task_id=t_b.id, depends_on_task_id=t_a.id)
        DependencyService.add_dependency(workflow_id=wf.id, task_id=t_c.id, depends_on_task_id=t_b.id)

        t_b.refresh_from_db()
        self.assertEqual(t_b.status, WorkflowTask.Status.PENDING)

        # Cycle A -> C rejected
        with self.assertRaises(ValidationError):
            DependencyService.add_dependency(workflow_id=wf.id, task_id=t_a.id, depends_on_task_id=t_c.id)

        # Cannot start B while A is incomplete
        with self.assertRaises(ValidationError):
            WorkflowOrchestrator.start_task(t_b.id)

        # Completing A promotes B -> READY
        WorkflowOrchestrator.start_task(t_a.id)
        WorkflowOrchestrator.complete_task(t_a.id)
        t_b.refresh_from_db()
        t_c.refresh_from_db()
        self.assertEqual(t_b.status, WorkflowTask.Status.READY)
        self.assertEqual(t_c.status, WorkflowTask.Status.PENDING)

    def test_required_vs_optional_cancellation_and_management_override_audit(self):
        visit = self._make_visit(suffix="CANC-1")
        wf = WorkflowOrchestrator.ensure_workflow_for_visit(visit)

        t_req, _ = WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type=DepartmentType.CLINICAL,
            task_type=WorkflowTask.TaskType.CONSULTATION,
            idempotency_key="req-consult",
            is_required=True,
        )
        t_opt, _ = WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type=DepartmentType.ACCOUNTING,
            task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT,
            idempotency_key="opt-bill",
            is_required=False,
        )

        # Optional cancellation does not block completion once required task completes
        WorkflowOrchestrator.cancel_task(t_opt.id, reason="Not applicable")
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)

        # Normal cancellation of required task blocks completion
        WorkflowOrchestrator.cancel_task(t_req.id, reason="Normal cancel")
        self.assertFalse(WorkflowOrchestrator.try_complete_visit(wf.id))
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)

        # Unauthorized doctor & cross-hospital admin cannot override
        with self.assertRaises(PermissionDenied):
            WorkflowOrchestrator.override_cancel_task(
                t_req.id, actor_user=self.doc_a_user, hospital_id=self.hospital_a.id, reason="Doctor override"
            )
        with self.assertRaises(PermissionDenied):
            WorkflowOrchestrator.override_cancel_task(
                t_req.id, actor_user=self.admin_b_user, hospital_id=self.hospital_a.id, reason="Cross hospital"
            )

        # Empty reason rejected
        with self.assertRaises(ValidationError):
            WorkflowOrchestrator.override_cancel_task(
                t_req.id, actor_user=self.admin_a_user, hospital_id=self.hospital_a.id, reason="   "
            )

        # Authorized same-hospital admin override completes workflow & visit
        WorkflowOrchestrator.override_cancel_task(
            t_req.id,
            actor_user=self.admin_a_user,
            hospital_id=self.hospital_a.id,
            reason="Patient left against medical advice",
        )
        wf.refresh_from_db()
        visit.refresh_from_db()
        t_req.refresh_from_db()
        self.assertTrue(t_req.override_approved)
        self.assertEqual(wf.status, WorkflowInstance.Status.COMPLETED)
        self.assertEqual(visit.status, PatientVisit.Status.COMPLETED)
        self.assertTrue(
            WorkflowTransition.objects.filter(
                workflow=wf,
                task=t_req,
                is_override=True,
                actor_user=self.admin_a_user,
                actor_employee=self.admin_a_emp,
                reason="Patient left against medical advice",
            ).exists()
        )

        # Completed workflow/visit cannot be reopened or overridden again
        with self.assertRaises(ValidationError):
            WorkflowOrchestrator.override_force_complete_workflow(
                wf.id, actor_user=self.admin_a_user, hospital_id=self.hospital_a.id, reason="Re-run"
            )

    def test_failed_task_blocks_completion_until_override_or_resolution(self):
        visit = self._make_visit(suffix="FAIL-1")
        wf = WorkflowOrchestrator.ensure_workflow_for_visit(visit)
        t_diag, _ = WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type=DepartmentType.DIAGNOSTIC,
            task_type=WorkflowTask.TaskType.DIAGNOSTIC_ORDER,
            idempotency_key="fail-diag",
            is_required=True,
        )
        WorkflowOrchestrator.fail_task(t_diag.id, error_message="Analyzer offline")
        self.assertFalse(WorkflowOrchestrator.try_complete_visit(wf.id))

        WorkflowOrchestrator.override_unblock_task(
            t_diag.id,
            actor_user=self.admin_a_user,
            hospital_id=self.hospital_a.id,
            reason="Analyzer restored",
        )
        WorkflowOrchestrator.complete_task(t_diag.id)
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.COMPLETED)


class WorkflowEventConcurrencyAndTransactionTests(TransactionTestCase):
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
            registration_number="HOSP-WF-TX",
            name="Workflow TX Hospital",
            address="Dhaka",
            phone="01700000201",
        )
        self.patient = Patient.objects.create(
            hospital=self.hospital,
            patient_number="PAT-WF-TX1",
            first_name="Salim",
            gender="male",
            phone="01700000202",
        )
        self.visit = PatientVisit.objects.create(
            hospital=self.hospital,
            patient=self.patient,
            visit_number="VIS-WF-TX-01",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        self.workflow = WorkflowOrchestrator.ensure_workflow_for_visit(self.visit)

    def test_savepoint_failure_rolls_back_partial_tasks_but_persists_failed_event(self):
        def failing_handler(event, wf):
            WorkflowOrchestrator.create_task(
                workflow=wf,
                department_type=DepartmentType.CLINICAL,
                task_type=WorkflowTask.TaskType.CONSULTATION,
                idempotency_key="partial-task-should-rollback",
            )
            raise RuntimeError("Simulated handler crash")

        with transaction.atomic():
            event = WorkflowOrchestrator.handle_event(
                hospital_id=self.hospital.id,
                event_type="consultation.completed",
                idempotency_key="evt-fail-savepoint-1",
                source_department=DepartmentType.CLINICAL,
                workflow_id=self.workflow.id,
                handler=failing_handler,
            )

        event.refresh_from_db()
        self.assertEqual(event.status, WorkflowEvent.Status.FAILED)
        self.assertEqual(event.attempts, 1)
        self.assertIn("Simulated handler crash", event.last_error)
        self.assertFalse(
            WorkflowTask.objects.filter(
                workflow=self.workflow,
                idempotency_key="partial-task-should-rollback",
            ).exists()
        )

    def test_outer_transaction_rollback_rolls_back_workflow_event(self):
        try:
            with transaction.atomic():
                WorkflowOrchestrator.handle_event(
                    hospital_id=self.hospital.id,
                    event_type="pharmacy.dispensed",
                    idempotency_key="evt-outer-rollback-1",
                    source_department=DepartmentType.PHARMACY,
                    workflow_id=self.workflow.id,
                )
                raise ValueError("Outer business error")
        except ValueError:
            pass

        self.assertFalse(
            WorkflowEvent.objects.filter(
                hospital=self.hospital,
                idempotency_key="evt-outer-rollback-1",
            ).exists()
        )

    def test_concurrent_duplicate_events_and_concurrent_retries_execute_once(self):
        call_count = 0
        count_lock = threading.Lock()

        def counting_handler(event, wf):
            nonlocal call_count
            WorkflowOrchestrator.create_task(
                workflow=wf,
                department_type=DepartmentType.CLINICAL,
                task_type=WorkflowTask.TaskType.CONSULTATION,
                idempotency_key="conc-task-1",
            )
            with count_lock:
                call_count += 1

        barrier = threading.Barrier(4)

        def send_dup():
            try:
                barrier.wait(timeout=10)
                return WorkflowOrchestrator.handle_event(
                    hospital_id=self.hospital.id,
                    event_type="visit.checked_in",
                    idempotency_key="evt-conc-dup-1",
                    source_department=DepartmentType.CLINICAL,
                    workflow_id=self.workflow.id,
                    handler=counting_handler,
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=4) as executor:
            events = list(executor.map(lambda _: send_dup(), range(4)))

        self.assertEqual(call_count, 1)
        self.assertEqual(len({e.id for e in events}), 1)
        self.assertEqual(WorkflowTask.objects.filter(workflow=self.workflow, idempotency_key="conc-task-1").count(), 1)

        # Now test concurrent retry on a failed event
        failed_evt = WorkflowEvent.objects.create(
            hospital=self.hospital,
            workflow=self.workflow,
            event_type="diagnostic.order_created",
            idempotency_key="evt-conc-retry-1",
            source_department=DepartmentType.DIAGNOSTIC,
            status=WorkflowEvent.Status.FAILED,
            attempts=1,
            last_error="Transient error",
        )

        retry_calls = 0
        retry_barrier = threading.Barrier(3)

        def retry_handler(event, wf):
            nonlocal retry_calls
            with count_lock:
                retry_calls += 1

        def do_retry():
            try:
                retry_barrier.wait(timeout=10)
                return WorkflowOrchestrator.retry_event(
                    failed_evt.id,
                    hospital_id=self.hospital.id,
                    handler=retry_handler,
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=3) as executor:
            retried = list(executor.map(lambda _: do_retry(), range(3)))

        self.assertEqual(retry_calls, 1)
        self.assertTrue(all(r.status == WorkflowEvent.Status.PROCESSED for r in retried))
