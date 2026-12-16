import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import connection, connections, transaction
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounting.models import Invoice, InvoiceItem, InvoiceStatus
from apps.accounting.rls import accounting_rls_context
from apps.accounting.services import (
    create_visit_invoice,
    issue_invoice,
    post_consultation_to_invoice,
)
from apps.clinic.models import Consultation, Prescription, PrescriptionItem
from apps.core.models import (
    ApprovalStatus,
    Department,
    DepartmentType,
    Employee,
    EmployeeRole,
    EmploymentStatus,
)
from apps.doctors.models import Doctor, DoctorDepartment
from apps.hospitals.models import Hospital
from apps.patients.models import Patient, PatientVisit
from apps.workflow.integrations import on_consultation_completed, on_pharmacy_dispensed
from apps.workflow.models import WorkflowEvent, WorkflowInstance, WorkflowTask, WorkflowTransition
from apps.workflow.services import WorkflowOrchestrator

User = get_user_model()


class Phase2D41BillingTaskTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.hospital = Hospital.objects.create(
            registration_number="HOSP-P2D41-A",
            name="Phase 2D.4.1 Hospital",
            address="Dhaka",
            phone="01770000001",
        )
        cls.doc_user = User.objects.create_user(email="doc.p2d41@a.org", password="Password123!")
        cls.doc_emp = Employee.objects.create(
            user=cls.doc_user,
            hospital=cls.hospital,
            employee_id="DOC-P2D41",
            designation="Consultant",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.doc_dept = DoctorDepartment.objects.create(hospital=cls.hospital, name="General Medicine")
        cls.doctor = Doctor.objects.create(
            hospital=cls.hospital,
            department=cls.doc_dept,
            employee=cls.doc_emp,
            doctor_code="D-P2D41",
            first_name="Dr",
            last_name="Billing",
            consultation_fee=Decimal("500.00"),
        )
        cls.clinical_dept = Department.objects.create(
            hospital=cls.hospital,
            name="Clinical P2D41",
            department_type=DepartmentType.CLINICAL,
        )
        cls.patient = Patient.objects.create(
            hospital=cls.hospital,
            patient_number="PAT-P2D41",
            first_name="Test",
            last_name="Patient",
            gender="male",
            date_of_birth="1992-01-01",
            phone="01770000002",
        )

    def _create_visit_and_consultation(self, suffix="1"):
        visit = PatientVisit.objects.create(
            hospital=self.hospital,
            patient=self.patient,
            visit_number=f"VIS-P2D41-{suffix}",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        consultation = Consultation.objects.create(
            hospital=self.hospital,
            doctor=self.doctor,
            patient_visit=visit,
            complaints="Fever and headache",
        )
        return visit, consultation

    def test_consultation_completion_creates_required_billing_settlement_task(self):
        visit, consultation = self._create_visit_and_consultation("create")
        wf = WorkflowOrchestrator.ensure_workflow_for_visit(visit)

        on_consultation_completed(
            consultation,
            actor_user=self.doc_user,
            actor_employee=self.doc_emp,
        )

        billing_task = WorkflowTask.objects.get(
            workflow=wf,
            task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT,
        )
        self.assertEqual(billing_task.department_type, DepartmentType.ACCOUNTING)
        self.assertTrue(billing_task.is_required)
        self.assertEqual(billing_task.status, WorkflowTask.Status.READY)
        self.assertEqual(billing_task.idempotency_key, f"billing_settlement:{visit.id}")
        self.assertEqual(billing_task.reference_model, "")
        self.assertIsNone(billing_task.reference_id)

        visit.refresh_from_db()
        wf.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)
        self.assertEqual(wf.status, WorkflowInstance.Status.ACTIVE)

    def test_repeated_consultation_completion_is_idempotent_for_billing_task(self):
        visit, consultation = self._create_visit_and_consultation("idem")
        wf = WorkflowOrchestrator.ensure_workflow_for_visit(visit)

        for _ in range(2):
            on_consultation_completed(
                consultation,
                actor_user=self.doc_user,
                actor_employee=self.doc_emp,
            )

        billing_tasks = WorkflowTask.objects.filter(
            workflow=wf,
            task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT,
        )
        self.assertEqual(billing_tasks.count(), 1)

    def test_empty_prescription_skips_pharmacy_but_keeps_diagnostic_and_billing_gates(self):
        from apps.diagnostic.models import TestOrder

        visit, consultation = self._create_visit_and_consultation("empty-rx")
        empty_rx = Prescription.objects.create(hospital=self.hospital, consultation=consultation)
        order = TestOrder.objects.create(
            hospital_id=self.hospital.id,
            patient=self.patient,
            patient_visit=visit,
            source_type=TestOrder.SourceType.INTERNAL_PRESCRIPTION,
            internal_prescription=empty_rx,
        )
        wf = WorkflowOrchestrator.ensure_workflow_for_visit(visit)

        on_consultation_completed(
            consultation, actor_user=self.doc_user, actor_employee=self.doc_emp
        )

        self.assertFalse(WorkflowTask.objects.filter(
            workflow=wf,
            task_type=WorkflowTask.TaskType.PHARMACY_DISPENSE,
            reference_id=empty_rx.id,
        ).exists())
        self.assertTrue(WorkflowTask.objects.filter(
            workflow=wf,
            task_type=WorkflowTask.TaskType.DIAGNOSTIC_ORDER,
            reference_id=order.id,
            is_required=True,
        ).exists())
        billing = WorkflowTask.objects.get(
            workflow=wf, task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT
        )
        self.assertTrue(billing.is_required)
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)

        diagnostic = WorkflowTask.objects.get(
            workflow=wf, task_type=WorkflowTask.TaskType.DIAGNOSTIC_ORDER
        )
        WorkflowOrchestrator.complete_task(diagnostic.id, reason="Diagnostic test complete")
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)
        WorkflowOrchestrator.complete_task(billing.id, reason="Settlement complete")
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)
        checkout_task = WorkflowTask.objects.get(
            workflow=wf, task_type=WorkflowTask.TaskType.CLINIC_CHECKOUT
        )
        WorkflowOrchestrator.complete_task(checkout_task.id, reason="Clinic checkout complete")
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.COMPLETED)

    def test_catalog_and_manual_prescriptions_create_idempotent_pharmacy_tasks(self):
        visit, consultation = self._create_visit_and_consultation("rx-items")
        catalog_rx = Prescription.objects.create(hospital=self.hospital, consultation=consultation)
        manual_rx = Prescription.objects.create(hospital=self.hospital, consultation=consultation)
        PrescriptionItem.objects.create(
            hospital=self.hospital,
            prescription=catalog_rx,
            medicine_id=uuid.uuid4(),
            dosage="1 tablet",
            frequency="twice daily",
            duration_days=5,
            quantity=10,
        )
        PrescriptionItem.objects.create(
            hospital=self.hospital,
            prescription=manual_rx,
            manual_medicine_name="Manual medicine",
            manual_medicine_details="Clinician-entered product",
            dosage="1 dose",
            frequency="once daily",
            duration_days=3,
            quantity=3,
        )
        wf = WorkflowOrchestrator.ensure_workflow_for_visit(visit)

        for _ in range(2):
            on_consultation_completed(
                consultation, actor_user=self.doc_user, actor_employee=self.doc_emp
            )

        pharmacy_tasks = WorkflowTask.objects.filter(
            workflow=wf, task_type=WorkflowTask.TaskType.PHARMACY_DISPENSE
        )
        self.assertEqual(pharmacy_tasks.count(), 2)
        self.assertEqual(
            set(pharmacy_tasks.values_list("reference_id", flat=True)),
            {catalog_rx.id, manual_rx.id},
        )
        self.assertTrue(all(pharmacy_tasks.values_list("is_required", flat=True)))

    def test_pharmacy_dispense_event_completes_only_matching_prescription_task(self):
        from types import SimpleNamespace
        from apps.pharmacy.models import MedicineSale

        visit, consultation = self._create_visit_and_consultation("rx-dispensed")
        rx = Prescription.objects.create(hospital=self.hospital, consultation=consultation)
        PrescriptionItem.objects.create(
            hospital=self.hospital,
            prescription=rx,
            medicine_id=uuid.uuid4(),
            dosage="1 tablet",
            frequency="daily",
            duration_days=1,
            quantity=1,
        )
        wf = WorkflowOrchestrator.ensure_workflow_for_visit(visit)
        on_consultation_completed(consultation, actor_user=self.doc_user, actor_employee=self.doc_emp)
        task = WorkflowTask.objects.get(
            workflow=wf, idempotency_key=f"pharmacy_dispense:{rx.id}"
        )

        on_pharmacy_dispensed(
            SimpleNamespace(id=uuid.uuid4(), status=MedicineSale.Status.COMPLETED),
            rx,
            "fully_dispensed",
        )

        task.refresh_from_db()
        self.assertEqual(task.status, WorkflowTask.Status.COMPLETED)
        self.assertEqual(task.reference_id, rx.id)

    def test_consultation_completion_without_prior_workflow_creates_billing_task(self):
        visit, consultation = self._create_visit_and_consultation("nowf")
        self.assertFalse(WorkflowInstance.objects.filter(patient_visit=visit).exists())

        on_consultation_completed(
            consultation,
            actor_user=self.doc_user,
            actor_employee=self.doc_emp,
        )

        wf = WorkflowInstance.objects.get(patient_visit=visit)
        cons_task = WorkflowTask.objects.get(workflow=wf, task_type=WorkflowTask.TaskType.CONSULTATION)
        billing_task = WorkflowTask.objects.get(workflow=wf, task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT)

        self.assertEqual(cons_task.status, WorkflowTask.Status.COMPLETED)
        self.assertEqual(billing_task.status, WorkflowTask.Status.READY)
        self.assertTrue(billing_task.is_required)

        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)

    def test_visit_completes_once_billing_settlement_completes(self):
        visit, consultation = self._create_visit_and_consultation("complete")

        on_consultation_completed(
            consultation,
            actor_user=self.doc_user,
            actor_employee=self.doc_emp,
        )

        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)

        billing_task = WorkflowTask.objects.get(
            patient_visit=visit,
            task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT,
        )
        WorkflowOrchestrator.complete_task(
            billing_task.id,
            actor_user=self.doc_user,
            actor_employee=self.doc_emp,
            reason="Billing settled in test",
        )

        visit.refresh_from_db()
        wf = WorkflowInstance.objects.get(patient_visit=visit)
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)
        self.assertEqual(wf.status, WorkflowInstance.Status.ACTIVE)

        checkout_task = WorkflowTask.objects.get(
            patient_visit=visit,
            task_type=WorkflowTask.TaskType.CLINIC_CHECKOUT,
        )
        WorkflowOrchestrator.complete_task(
            checkout_task.id,
            actor_user=self.doc_user,
            actor_employee=self.doc_emp,
            reason="Clinic checkout complete",
        )

        visit.refresh_from_db()
        wf.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.COMPLETED)
        self.assertEqual(wf.status, WorkflowInstance.Status.COMPLETED)

    def test_accounting_locks_workflow_visit_tasks_before_rls_and_invoice(self):
        visit, consultation = self._create_visit_and_consultation("locks")
        on_consultation_completed(
            consultation,
            actor_user=self.doc_user,
            actor_employee=self.doc_emp,
        )

        invoice = create_visit_invoice(
            hospital_id=self.hospital.id,
            patient_visit_id=visit.id,
            created_by_hospital_user_id=self.doc_emp.id,
        )

        with CaptureQueriesContext(connection) as ctx:
            post_consultation_to_invoice(
                consultation_id=consultation.id,
                invoice_id=invoice.id,
                department_id=self.clinical_dept.id,
            )

        sqls = [q["sql"] for q in ctx.captured_queries]

        def first_lock_idx(substr):
            for idx, sql in enumerate(sqls):
                if substr in sql and "FOR UPDATE" in sql:
                    return idx
            return None

        def first_idx(substr):
            for idx, sql in enumerate(sqls):
                if substr in sql:
                    return idx
            return None

        idx_wf = first_lock_idx('"workflow_instances"')
        idx_visit = first_lock_idx('"patient_visits"')
        idx_task = first_lock_idx('"workflow_tasks"')
        idx_role_set = first_idx("SET LOCAL ROLE hms_app")
        idx_role_reset = first_idx("RESET ROLE")

        self.assertIsNotNone(idx_wf)
        self.assertIsNotNone(idx_visit)
        self.assertIsNotNone(idx_task)
        self.assertIsNotNone(idx_role_set)
        self.assertIsNotNone(idx_role_reset)

        # Canonical lock order before entering hms_app RLS context
        self.assertLess(idx_wf, idx_visit)
        self.assertLess(idx_visit, idx_task)
        self.assertLess(idx_task, idx_role_set)
        self.assertIn("ORDER BY", sqls[idx_task])
        self.assertIn("FOR UPDATE", sqls[idx_task])

        # Neither workflow_tasks nor patient_visits may be queried while hms_app is active
        rls_sqls = sqls[idx_role_set:idx_role_reset]
        for sql in rls_sqls:
            self.assertNotIn('"workflow_tasks"', sql)
            self.assertNotIn('"patient_visits"', sql)
            self.assertNotIn('"workflow_instances"', sql)


class Phase2D41LockOrderConcurrencyTests(TransactionTestCase):
    """
    PostgreSQL concurrency test verifying canonical lock ordering between
    on_consultation_completed() and Accounting invoice creation/posting/issuing.
    """

    def _fixture_teardown(self):
        if not hasattr(self, "hospital"):
            return
        # Transactions are append-only and Payment uses PROTECT on Invoice/Hospital.
        # Scope cleanup strictly to this test's own hospital so prior tests' financial
        # records are never touched and TRUNCATE triggers are not fired.
        InvoiceItem.objects.filter(invoice__hospital_id=self.hospital.id).delete()
        Invoice.objects.filter(hospital_id=self.hospital.id).delete()
        WorkflowTransition.objects.filter(hospital=self.hospital).delete()
        WorkflowTask.objects.filter(hospital=self.hospital).delete()
        WorkflowEvent.objects.filter(hospital=self.hospital).delete()
        WorkflowInstance.objects.filter(hospital=self.hospital).delete()
        Consultation.objects.filter(hospital=self.hospital).delete()
        PatientVisit.objects.filter(hospital=self.hospital).delete()
        Patient.objects.filter(hospital=self.hospital).delete()
        Doctor.objects.filter(hospital=self.hospital).delete()
        DoctorDepartment.objects.filter(hospital=self.hospital).delete()
        Employee.objects.filter(hospital=self.hospital).delete()
        User.objects.filter(id=self.doc_user.id).delete()
        Department.objects.filter(hospital=self.hospital).delete()
        Hospital.objects.filter(id=self.hospital.id).delete()

    def setUp(self):
        self.hospital = Hospital.objects.create(
            registration_number=f"HOSP-TX-{uuid.uuid4().hex[:6]}",
            name="Phase 2D.4.1 TX Hospital",
            address="Dhaka",
            phone="01770000099",
        )
        self.clinical_dept = Department.objects.create(
            hospital=self.hospital,
            name="Clinical TX",
            department_type=DepartmentType.CLINICAL,
        )
        Department.objects.create(
            hospital=self.hospital,
            name="Accounting",
            department_type=DepartmentType.ACCOUNTING,
        )
        self.doc_user = User.objects.create_user(email="doc.tx2d41@a.org", password="Password123!")
        self.doc_emp = Employee.objects.create(
            user=self.doc_user,
            hospital=self.hospital,
            employee_id="DOC-TX-2D41",
            designation="Doctor",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        self.doc_dept = DoctorDepartment.objects.create(hospital=self.hospital, name="Medicine")
        self.doctor = Doctor.objects.create(
            hospital=self.hospital,
            department=self.doc_dept,
            employee=self.doc_emp,
            doctor_code="D-TX-2D41",
            first_name="Tx",
            last_name="Doctor",
            consultation_fee=Decimal("600.00"),
        )
        self.patient = Patient.objects.create(
            hospital=self.hospital,
            patient_number="PAT-TX-2D41",
            first_name="Tx",
            last_name="Patient",
            gender="male",
            date_of_birth="1990-05-05",
            phone="01770000098",
        )
        self.visit = PatientVisit.objects.create(
            hospital=self.hospital,
            patient=self.patient,
            visit_number="VIS-TX-2D41",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        self.consultation = Consultation.objects.create(
            hospital=self.hospital,
            doctor=self.doctor,
            patient_visit=self.visit,
            complaints="Concurrent test",
        )
        WorkflowOrchestrator.ensure_workflow_for_visit(self.visit)

    def test_concurrent_consultation_completion_and_invoice_operations_no_deadlock(self):
        barrier = threading.Barrier(2)

        def run_consultation_completion():
            try:
                barrier.wait(timeout=5)
                on_consultation_completed(
                    self.consultation,
                    actor_user=self.doc_user,
                    actor_employee=self.doc_emp,
                )
            finally:
                connections.close_all()

        def run_invoice_flow():
            try:
                barrier.wait(timeout=5)
                inv = create_visit_invoice(
                    hospital_id=self.hospital.id,
                    patient_visit_id=self.visit.id,
                    created_by_hospital_user_id=self.doc_emp.id,
                )
                post_consultation_to_invoice(
                    consultation_id=self.consultation.id,
                    invoice_id=inv.id,
                    department_id=self.clinical_dept.id,
                )
                issue_invoice(
                    invoice_id=inv.id,
                    hospital_id=self.hospital.id,
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(run_consultation_completion)
            f2 = pool.submit(run_invoice_flow)
            f1.result()
            f2.result()

        self.visit.refresh_from_db()
        self.assertEqual(self.visit.status, PatientVisit.Status.IN_PROGRESS)
        billing_tasks = WorkflowTask.objects.filter(
            patient_visit=self.visit,
            task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT,
        )
        self.assertEqual(billing_tasks.count(), 1)
        self.assertEqual(billing_tasks.first().status, WorkflowTask.Status.READY)

        with transaction.atomic():
            with accounting_rls_context(self.hospital.id):
                invoices = Invoice.objects.filter(patient_visit_id=self.visit.id)
                self.assertEqual(invoices.count(), 1)
                self.assertEqual(invoices.first().status, InvoiceStatus.ISSUED)
