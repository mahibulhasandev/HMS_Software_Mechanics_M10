import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import DatabaseError, connection, connections, transaction
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounting.models import (
    Account,
    AccountType,
    IncomeCategory,
    Invoice,
    InvoiceItem,
    InvoiceStatus,
    Payment,
    PaymentKind,
    PaymentMethod,
    PaymentStatus,
    Transaction,
    TransactionType,
)
from apps.accounting.rls import accounting_rls_context
from apps.accounting.services import (
    create_visit_invoice,
    issue_invoice,
    post_consultation_to_invoice,
    recalculate_invoice_settlement,
    record_invoice_payment,
)
from apps.clinic.models import Consultation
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
from apps.workflow.integrations import on_consultation_completed, on_invoice_payment_recorded
from apps.workflow.models import WorkflowEvent, WorkflowInstance, WorkflowTask, WorkflowTransition
from apps.workflow.services import WorkflowOrchestrator

User = get_user_model()


class Phase2D42PaymentServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-P2D42-A",
            name="Phase 2D.4.2 Hospital A",
            address="Dhaka",
            phone="01780000001",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-P2D42-B",
            name="Phase 2D.4.2 Hospital B",
            address="Chattogram",
            phone="01780000002",
        )
        cls.clinical_dept_a = Department.objects.create(
            hospital=cls.hospital_a,
            name="Clinical A",
            department_type=DepartmentType.CLINICAL,
        )
        cls.doc_user = User.objects.create_user(email="doc.p2d42@a.org", password="Password123!")
        cls.doc_emp = Employee.objects.create(
            user=cls.doc_user,
            hospital=cls.hospital_a,
            employee_id="DOC-P2D42",
            designation="Doctor",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.cashier_user = User.objects.create_user(email="cashier.p2d42@a.org", password="Password123!")
        cls.cashier_emp = Employee.objects.create(
            user=cls.cashier_user,
            hospital=cls.hospital_a,
            employee_id="CSH-P2D42",
            designation="Cashier",
            role=EmployeeRole.ACCOUNTANT,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.doc_dept = DoctorDepartment.objects.create(hospital=cls.hospital_a, name="Medicine")
        cls.doctor = Doctor.objects.create(
            hospital=cls.hospital_a,
            department=cls.doc_dept,
            employee=cls.doc_emp,
            doctor_code="D-P2D42",
            first_name="Dr",
            last_name="Pay",
            consultation_fee=Decimal("500.00"),
        )
        cls.patient_a = Patient.objects.create(
            hospital=cls.hospital_a,
            patient_number="PAT-P2D42-A",
            first_name="Pay",
            last_name="Patient",
            gender="male",
            date_of_birth="1990-01-01",
            phone="01780000003",
        )
        with accounting_rls_context(cls.hospital_a.id):
            cls.cash_account_a = Account.objects.create(
                hospital_id=cls.hospital_a.id,
                name="Main Cash A",
                account_type=AccountType.CASH,
                account_number="CASH-A-01",
                opening_balance=Decimal("0.00"),
                is_active=True,
            )
            cls.bank_account_a = Account.objects.create(
                hospital_id=cls.hospital_a.id,
                name="Main Bank A",
                account_type=AccountType.BANK,
                account_number="BANK-A-01",
                opening_balance=Decimal("0.00"),
                is_active=True,
            )
            cls.income_cat_a = IncomeCategory.objects.create(
                hospital_id=cls.hospital_a.id,
                department_id=cls.clinical_dept_a.id,
                name="OPD Consultation",
            )
        with accounting_rls_context(cls.hospital_b.id):
            cls.cash_account_b = Account.objects.create(
                hospital_id=cls.hospital_b.id,
                name="Main Cash B",
                account_type=AccountType.CASH,
                account_number="CASH-B-01",
                opening_balance=Decimal("0.00"),
                is_active=True,
            )

    def _create_completed_consultation_and_issued_invoice(self, suffix="1", fee=Decimal("500.00")):
        self.doctor.consultation_fee = fee
        self.doctor.save(update_fields=["consultation_fee"])

        visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number=f"VIS-P2D42-{suffix}",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        consultation = Consultation.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor,
            patient_visit=visit,
            complaints="Consultation for billing",
        )
        on_consultation_completed(
            consultation,
            actor_user=self.doc_user,
            actor_employee=self.doc_emp,
        )
        invoice = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=visit.id,
            created_by_hospital_user_id=self.cashier_emp.id,
        )
        post_consultation_to_invoice(
            consultation_id=consultation.id,
            invoice_id=invoice.id,
            department_id=self.clinical_dept_a.id,
        )
        invoice = issue_invoice(invoice_id=invoice.id, hospital_id=self.hospital_a.id)
        return visit, consultation, invoice

    def test_partial_and_full_payment_settles_invoice_and_completes_visit(self):
        visit, _, invoice = self._create_completed_consultation_and_issued_invoice("full", Decimal("500.00"))

        p1, created1 = record_invoice_payment(
            hospital_id=self.hospital_a.id,
            invoice_id=invoice.id,
            account_id=self.cash_account_a.id,
            amount=Decimal("200.00"),
            method=PaymentMethod.CASH,
            received_by_hospital_user_id=self.cashier_emp.id,
            idempotency_key="pay-partial-1",
            income_category_id=self.income_cat_a.id,
            reference_no="RCPT-001",
        )
        self.assertTrue(created1)
        self.assertEqual(p1.kind, PaymentKind.PAYMENT)
        self.assertEqual(p1.status, PaymentStatus.COMPLETED)

        with accounting_rls_context(self.hospital_a.id):
            invoice.refresh_from_db()
            self.assertEqual(invoice.amount_paid, Decimal("200.00"))
            self.assertEqual(invoice.status, InvoiceStatus.PARTIALLY_PAID)
            tx1 = Transaction.objects.get(payment=p1)
            self.assertEqual(tx1.transaction_type, TransactionType.INCOME)
            self.assertEqual(tx1.amount, Decimal("200.00"))
            self.assertEqual(tx1.income_category_id, self.income_cat_a.id)

        visit.refresh_from_db()
        billing_task = WorkflowTask.objects.get(
            patient_visit=visit,
            task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT,
        )
        self.assertEqual(billing_task.status, WorkflowTask.Status.READY)
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)

        p2, created2 = record_invoice_payment(
            hospital_id=self.hospital_a.id,
            invoice_id=invoice.id,
            account_id=self.bank_account_a.id,
            amount=Decimal("300.00"),
            method=PaymentMethod.CARD,
            received_by_hospital_user_id=self.cashier_emp.id,
            idempotency_key="pay-partial-2",
            reference_no="RCPT-002",
        )
        self.assertTrue(created2)

        with accounting_rls_context(self.hospital_a.id):
            invoice.refresh_from_db()
            self.assertEqual(invoice.amount_paid, Decimal("500.00"))
            self.assertEqual(invoice.status, InvoiceStatus.PAID)

        from apps.workflow.services import WorkflowOrchestrator

        visit.refresh_from_db()
        billing_task.refresh_from_db()
        wf = WorkflowInstance.objects.get(patient_visit=visit)
        self.assertEqual(billing_task.status, WorkflowTask.Status.COMPLETED)
        self.assertEqual(wf.status, WorkflowInstance.Status.ACTIVE)
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)

        WorkflowOrchestrator.checkout_visit(visit.id, actor_user=self.doc_user)
        visit.refresh_from_db()
        wf.refresh_from_db()
        self.assertEqual(wf.status, WorkflowInstance.Status.COMPLETED)
        self.assertEqual(visit.status, PatientVisit.Status.COMPLETED)

        # Append-only trigger still blocks Transaction mutation
        with self.assertRaisesMessage(DatabaseError, "Transactions are append-only"):
            with transaction.atomic():
                Transaction.objects.filter(pk=tx1.pk).update(description="Tampered")

    def test_payment_validation_rejects_invalid_amounts_statuses_and_cross_tenant(self):
        visit, _, invoice = self._create_completed_consultation_and_issued_invoice("val", Decimal("500.00"))

        # Zero, negative, float, >2 decimal places, and empty idempotency key
        for bad_amount in (Decimal("0.00"), Decimal("-10.00"), 100.0, Decimal("10.123"), True):
            with self.assertRaises(ValidationError):
                record_invoice_payment(
                    hospital_id=self.hospital_a.id,
                    invoice_id=invoice.id,
                    account_id=self.cash_account_a.id,
                    amount=bad_amount,
                    method=PaymentMethod.CASH,
                    received_by_hospital_user_id=self.cashier_emp.id,
                    idempotency_key=f"bad-{bad_amount}",
                )

        with self.assertRaises(ValidationError):
            record_invoice_payment(
                hospital_id=self.hospital_a.id,
                invoice_id=invoice.id,
                account_id=self.cash_account_a.id,
                amount=Decimal("100.00"),
                method=PaymentMethod.CASH,
                received_by_hospital_user_id=self.cashier_emp.id,
                idempotency_key="   ",
            )

        # Overpayment rejected
        with self.assertRaises(ValidationError):
            record_invoice_payment(
                hospital_id=self.hospital_a.id,
                invoice_id=invoice.id,
                account_id=self.cash_account_a.id,
                amount=Decimal("500.01"),
                method=PaymentMethod.CASH,
                received_by_hospital_user_id=self.cashier_emp.id,
                idempotency_key="overpay-1",
            )

        # Cross-tenant account rejected
        with self.assertRaises(ValidationError):
            record_invoice_payment(
                hospital_id=self.hospital_a.id,
                invoice_id=invoice.id,
                account_id=self.cash_account_b.id,
                amount=Decimal("100.00"),
                method=PaymentMethod.CASH,
                received_by_hospital_user_id=self.cashier_emp.id,
                idempotency_key="cross-tenant-acc",
            )

        # DRAFT invoice rejected
        draft_inv = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=visit.id,
            created_by_hospital_user_id=self.cashier_emp.id,
            allow_multiple=True,
        )
        with self.assertRaises(ValidationError):
            record_invoice_payment(
                hospital_id=self.hospital_a.id,
                invoice_id=draft_inv.id,
                account_id=self.cash_account_a.id,
                amount=Decimal("50.00"),
                method=PaymentMethod.CASH,
                received_by_hospital_user_id=self.cashier_emp.id,
                idempotency_key="draft-inv-pay",
            )

        # VOIDED invoice rejected
        with accounting_rls_context(self.hospital_a.id):
            Invoice.objects.filter(id=draft_inv.id).update(status=InvoiceStatus.VOIDED)
        with self.assertRaises(ValidationError):
            record_invoice_payment(
                hospital_id=self.hospital_a.id,
                invoice_id=draft_inv.id,
                account_id=self.cash_account_a.id,
                amount=Decimal("50.00"),
                method=PaymentMethod.CASH,
                received_by_hospital_user_id=self.cashier_emp.id,
                idempotency_key="void-inv-pay",
            )

        # Full payment then PAID invoice rejects further payments
        record_invoice_payment(
            hospital_id=self.hospital_a.id,
            invoice_id=invoice.id,
            account_id=self.cash_account_a.id,
            amount=Decimal("500.00"),
            method=PaymentMethod.CASH,
            received_by_hospital_user_id=self.cashier_emp.id,
            idempotency_key="full-pay-val",
        )
        with self.assertRaises(ValidationError):
            record_invoice_payment(
                hospital_id=self.hospital_a.id,
                invoice_id=invoice.id,
                account_id=self.cash_account_a.id,
                amount=Decimal("1.00"),
                method=PaymentMethod.CASH,
                received_by_hospital_user_id=self.cashier_emp.id,
                idempotency_key="extra-after-paid",
            )

    def test_settlement_ignores_non_completed_payments(self):
        _, _, invoice = self._create_completed_consultation_and_issued_invoice("noncomp", Decimal("500.00"))
        with accounting_rls_context(self.hospital_a.id):
            for st in (PaymentStatus.PENDING, PaymentStatus.FAILED, PaymentStatus.VOIDED):
                Payment.objects.create(
                    hospital_id=self.hospital_a.id,
                    invoice=invoice,
                    account=self.cash_account_a,
                    received_by_hospital_user_id=self.cashier_emp.id,
                    refunded_payment=None,
                    amount=Decimal("100.00"),
                    method=PaymentMethod.CASH,
                    kind=PaymentKind.PAYMENT,
                    status=st,
                    reference_no=f"NONCOMP-{st}",
                    paid_at=timezone.now(),
                )
            locked_inv = Invoice.objects.select_for_update().get(id=invoice.id)
            recalculate_invoice_settlement(locked_inv)
            self.assertEqual(locked_inv.amount_paid, Decimal("0.00"))
            self.assertEqual(locked_inv.status, InvoiceStatus.ISSUED)

    def test_idempotency_returns_existing_without_duplicate_tx_or_event_and_rejects_mismatch(self):
        _, _, invoice = self._create_completed_consultation_and_issued_invoice("idem", Decimal("500.00"))

        p1, c1 = record_invoice_payment(
            hospital_id=self.hospital_a.id,
            invoice_id=invoice.id,
            account_id=self.cash_account_a.id,
            amount=Decimal("250.00"),
            method=PaymentMethod.CASH,
            received_by_hospital_user_id=self.cashier_emp.id,
            idempotency_key="idem-key-1",
        )
        p2, c2 = record_invoice_payment(
            hospital_id=self.hospital_a.id,
            invoice_id=invoice.id,
            account_id=self.cash_account_a.id,
            amount=Decimal("250.00"),
            method=PaymentMethod.CASH,
            received_by_hospital_user_id=self.cashier_emp.id,
            idempotency_key="idem-key-1",
        )
        self.assertTrue(c1)
        self.assertFalse(c2)
        self.assertEqual(p1.id, p2.id)

        with accounting_rls_context(self.hospital_a.id):
            self.assertEqual(Transaction.objects.filter(payment=p1).count(), 1)
        self.assertEqual(
            WorkflowEvent.objects.filter(
                hospital_id=self.hospital_a.id,
                idempotency_key=f"accounting.payment_recorded:{p1.id}",
            ).count(),
            1,
        )

        # Mismatched amount/account/method with same key must fail
        with self.assertRaises(ValidationError):
            record_invoice_payment(
                hospital_id=self.hospital_a.id,
                invoice_id=invoice.id,
                account_id=self.cash_account_a.id,
                amount=Decimal("260.00"),
                method=PaymentMethod.CASH,
                received_by_hospital_user_id=self.cashier_emp.id,
                idempotency_key="idem-key-1",
            )
        with self.assertRaises(ValidationError):
            record_invoice_payment(
                hospital_id=self.hospital_a.id,
                invoice_id=invoice.id,
                account_id=self.bank_account_a.id,
                amount=Decimal("250.00"),
                method=PaymentMethod.CASH,
                received_by_hospital_user_id=self.cashier_emp.id,
                idempotency_key="idem-key-1",
            )

    def test_multi_invoice_visit_stays_open_until_all_non_voided_invoices_paid(self):
        visit, _, inv1 = self._create_completed_consultation_and_issued_invoice("multi", Decimal("500.00"))
        cons2 = Consultation.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor,
            patient_visit=visit,
            complaints="Second consultation for extra invoice",
        )
        inv2 = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=visit.id,
            created_by_hospital_user_id=self.cashier_emp.id,
            allow_multiple=True,
        )
        post_consultation_to_invoice(
            consultation_id=cons2.id,
            invoice_id=inv2.id,
            department_id=self.clinical_dept_a.id,
        )
        inv2 = issue_invoice(invoice_id=inv2.id, hospital_id=self.hospital_a.id)

        # Pay inv1 in full -> inv2 is still ISSUED -> billing_settlement stays READY
        record_invoice_payment(
            hospital_id=self.hospital_a.id,
            invoice_id=inv1.id,
            account_id=self.cash_account_a.id,
            amount=Decimal("500.00"),
            method=PaymentMethod.CASH,
            received_by_hospital_user_id=self.cashier_emp.id,
            idempotency_key="multi-inv1",
        )
        visit.refresh_from_db()
        billing_task = WorkflowTask.objects.get(
            patient_visit=visit,
            task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT,
        )
        self.assertEqual(billing_task.status, WorkflowTask.Status.READY)
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)

        # Pay inv2 in full -> all non-VOIDED invoices PAID -> billing_settlement & visit COMPLETED
        record_invoice_payment(
            hospital_id=self.hospital_a.id,
            invoice_id=inv2.id,
            account_id=self.cash_account_a.id,
            amount=Decimal("500.00"),
            method=PaymentMethod.CASH,
            received_by_hospital_user_id=self.cashier_emp.id,
            idempotency_key="multi-inv2",
        )
        from apps.workflow.services import WorkflowOrchestrator

        visit.refresh_from_db()
        billing_task.refresh_from_db()
        self.assertEqual(billing_task.status, WorkflowTask.Status.COMPLETED)
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)
        WorkflowOrchestrator.checkout_visit(visit.id, actor_user=self.doc_user)
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.COMPLETED)

    def test_failed_workflow_event_retry_completes_billing_without_duplicate_ledger(self):
        visit, _, invoice = self._create_completed_consultation_and_issued_invoice("retry", Decimal("500.00"))
        # Record payment while simulating a failed WorkflowEvent
        with accounting_rls_context(self.hospital_a.id):
            payment = Payment.objects.create(
                hospital_id=self.hospital_a.id,
                invoice=invoice,
                account=self.cash_account_a,
                received_by_hospital_user_id=self.cashier_emp.id,
                refunded_payment=None,
                amount=Decimal("500.00"),
                method=PaymentMethod.CASH,
                kind=PaymentKind.PAYMENT,
                status=PaymentStatus.COMPLETED,
                reference_no="RETRY-01",
                idempotency_key="retry-pay-1",
                paid_at=timezone.now(),
            )
            Transaction.objects.create(
                hospital_id=self.hospital_a.id,
                account=self.cash_account_a,
                payment=payment,
                transaction_type=TransactionType.INCOME,
                amount=Decimal("500.00"),
                transaction_date=timezone.localdate(),
                description="Retry test tx",
            )
            locked_inv = Invoice.objects.select_for_update().get(id=invoice.id)
            recalculate_invoice_settlement(locked_inv)

        wf = WorkflowInstance.objects.get(patient_visit=visit)
        failed_evt = WorkflowEvent.objects.create(
            hospital=self.hospital_a,
            workflow=wf,
            event_type="accounting.payment_recorded",
            idempotency_key=f"accounting.payment_recorded:{payment.id}",
            source_department=DepartmentType.ACCOUNTING,
            source_object_id=payment.id,
            payload={
                "invoice_id": str(invoice.id),
                "payment_id": str(payment.id),
                "patient_visit_id": str(visit.id),
                "is_visit_settled": True,
            },
            status=WorkflowEvent.Status.FAILED,
            attempts=1,
            last_error="Simulated transient failure",
        )

        # Retry via on_invoice_payment_recorded -> handle_event finds FAILED event & dispatches
        retried = on_invoice_payment_recorded(
            hospital_id=self.hospital_a.id,
            patient_visit_id=visit.id,
            invoice_id=invoice.id,
            payment_id=payment.id,
            is_visit_settled=True,
        )
        from apps.workflow.services import WorkflowOrchestrator

        self.assertEqual(retried.id, failed_evt.id)
        self.assertEqual(retried.status, WorkflowEvent.Status.PROCESSED)
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)
        WorkflowOrchestrator.checkout_visit(visit.id, actor_user=self.doc_user)
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.COMPLETED)
        with accounting_rls_context(self.hospital_a.id):
            self.assertEqual(Transaction.objects.filter(payment=payment).count(), 1)

    def test_lock_order_before_rls_and_no_workflow_queries_under_hms_app(self):
        _, _, invoice = self._create_completed_consultation_and_issued_invoice("lockord", Decimal("500.00"))

        with CaptureQueriesContext(connection) as ctx:
            record_invoice_payment(
                hospital_id=self.hospital_a.id,
                invoice_id=invoice.id,
                account_id=self.cash_account_a.id,
                amount=Decimal("500.00"),
                method=PaymentMethod.CASH,
                received_by_hospital_user_id=self.cashier_emp.id,
                idempotency_key="lock-order-pay",
            )

        sqls = [q["sql"] for q in ctx.captured_queries]

        def first_lock_idx(substr):
            for idx, sql in enumerate(sqls):
                if substr in sql and "FOR UPDATE" in sql:
                    return idx
            return None

        idx_wf = first_lock_idx('"workflow_instances"')
        idx_visit = first_lock_idx('"patient_visits"')
        idx_task = first_lock_idx('"workflow_tasks"')
        idx_inv = first_lock_idx('"invoices"')

        self.assertIsNotNone(idx_wf)
        self.assertIsNotNone(idx_visit)
        self.assertIsNotNone(idx_task)
        self.assertIsNotNone(idx_inv)
        self.assertLess(idx_wf, idx_visit)
        self.assertLess(idx_visit, idx_task)
        self.assertLess(idx_task, idx_inv)

        in_rls = False
        for sql in sqls:
            if "SET LOCAL ROLE hms_app" in sql:
                in_rls = True
            elif "RESET ROLE" in sql:
                in_rls = False
            elif in_rls:
                self.assertNotIn('"workflow_instances"', sql)
                self.assertNotIn('"patient_visits"', sql)
                self.assertNotIn('"workflow_tasks"', sql)
                self.assertNotIn('"workflow_events"', sql)


class Phase2D42PaymentConcurrencyTests(TransactionTestCase):
    """
    PostgreSQL concurrency tests proving:
    1. Concurrent payments with distinct keys cannot overpay an invoice.
    2. Concurrent duplicate idempotency_key requests produce exactly one Payment/Transaction/Event.
    """

    def _fixture_teardown(self):
        # Transactions are append-only (trg_transactions_no_update_delete) and PROTECT Payment/Account.
        # Clean up non-protected workflow/clinical rows; each test uses a unique Hospital UUID.
        InvoiceItem.objects.filter(invoice__hospital_id=self.hospital.id).delete()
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

    def setUp(self):
        tag = uuid.uuid4().hex[:8]
        self.hospital = Hospital.objects.create(
            registration_number=f"HOSP-P2D42TX-{tag}",
            name=f"Phase 2D.4.2 TX Hospital {tag}",
            address="Dhaka",
            phone="01780000099",
        )
        self.clinical_dept = Department.objects.create(
            hospital=self.hospital,
            name=f"Clinical TX {tag}",
            department_type=DepartmentType.CLINICAL,
        )
        self.doc_user = User.objects.create_user(email=f"doc.tx2d42.{tag}@a.org", password="Password123!")
        self.doc_emp = Employee.objects.create(
            user=self.doc_user,
            hospital=self.hospital,
            employee_id=f"DOC-TX-{tag}",
            designation="Doctor",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        self.doc_dept = DoctorDepartment.objects.create(hospital=self.hospital, name=f"Medicine {tag}")
        self.doctor = Doctor.objects.create(
            hospital=self.hospital,
            department=self.doc_dept,
            employee=self.doc_emp,
            doctor_code=f"D-TX-{tag}",
            first_name="Tx",
            last_name="Doc",
            consultation_fee=Decimal("600.00"),
        )
        self.patient = Patient.objects.create(
            hospital=self.hospital,
            patient_number=f"PAT-TX-{tag}",
            first_name="Tx",
            last_name="Patient",
            gender="male",
            date_of_birth="1990-01-01",
            phone="01780000098",
        )
        self.visit = PatientVisit.objects.create(
            hospital=self.hospital,
            patient=self.patient,
            visit_number=f"VIS-TX-{tag}",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        self.consultation = Consultation.objects.create(
            hospital=self.hospital,
            doctor=self.doctor,
            patient_visit=self.visit,
            complaints="Concurrent payment test",
        )
        on_consultation_completed(
            self.consultation,
            actor_user=self.doc_user,
            actor_employee=self.doc_emp,
        )
        with transaction.atomic():
            with accounting_rls_context(self.hospital.id):
                self.account = Account.objects.create(
                    hospital_id=self.hospital.id,
                    name="TX Cash",
                    account_type=AccountType.CASH,
                    account_number="TX-CASH-01",
                    opening_balance=Decimal("0.00"),
                    is_active=True,
                )
        self.invoice = create_visit_invoice(
            hospital_id=self.hospital.id,
            patient_visit_id=self.visit.id,
            created_by_hospital_user_id=self.doc_emp.id,
        )
        post_consultation_to_invoice(
            consultation_id=self.consultation.id,
            invoice_id=self.invoice.id,
            department_id=self.clinical_dept.id,
        )
        self.invoice = issue_invoice(invoice_id=self.invoice.id, hospital_id=self.hospital.id)

    def test_concurrent_payments_cannot_overpay_invoice(self):
        barrier = threading.Barrier(2)
        results = []

        def pay(key):
            try:
                barrier.wait(timeout=5)
                p, created = record_invoice_payment(
                    hospital_id=self.hospital.id,
                    invoice_id=self.invoice.id,
                    account_id=self.account.id,
                    amount=Decimal("400.00"),
                    method=PaymentMethod.CASH,
                    received_by_hospital_user_id=self.doc_emp.id,
                    idempotency_key=key,
                )
                return ("ok", p.id, created)
            except ValidationError as exc:
                return ("rejected", str(exc))
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(pay, "conc-pay-1")
            f2 = pool.submit(pay, "conc-pay-2")
            results.append(f1.result())
            results.append(f2.result())

        ok_results = [r for r in results if r[0] == "ok"]
        rej_results = [r for r in results if r[0] == "rejected"]
        self.assertEqual(len(ok_results), 1)
        self.assertEqual(len(rej_results), 1)

        with transaction.atomic():
            with accounting_rls_context(self.hospital.id):
                self.invoice.refresh_from_db()
                self.assertEqual(self.invoice.amount_paid, Decimal("400.00"))
                self.assertEqual(self.invoice.status, InvoiceStatus.PARTIALLY_PAID)
                self.assertEqual(Payment.objects.filter(invoice=self.invoice).count(), 1)
                self.assertEqual(Transaction.objects.filter(hospital_id=self.hospital.id).count(), 1)

    def test_concurrent_duplicate_idempotency_key_creates_single_payment_and_tx(self):
        barrier = threading.Barrier(2)

        def pay_same():
            try:
                barrier.wait(timeout=5)
                return record_invoice_payment(
                    hospital_id=self.hospital.id,
                    invoice_id=self.invoice.id,
                    account_id=self.account.id,
                    amount=Decimal("600.00"),
                    method=PaymentMethod.CASH,
                    received_by_hospital_user_id=self.doc_emp.id,
                    idempotency_key="conc-dup-key",
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(pay_same)
            f2 = pool.submit(pay_same)
            p1, c1 = f1.result()
            p2, c2 = f2.result()

        self.assertEqual(p1.id, p2.id)
        self.assertEqual(sorted([c1, c2]), [False, True])

        with transaction.atomic():
            with accounting_rls_context(self.hospital.id):
                self.invoice.refresh_from_db()
                self.assertEqual(self.invoice.amount_paid, Decimal("600.00"))
                self.assertEqual(self.invoice.status, InvoiceStatus.PAID)
                self.assertEqual(Payment.objects.filter(invoice=self.invoice).count(), 1)
                self.assertEqual(Transaction.objects.filter(hospital_id=self.hospital.id).count(), 1)

        from apps.workflow.services import WorkflowOrchestrator

        self.visit.refresh_from_db()
        self.assertEqual(self.visit.status, PatientVisit.Status.IN_PROGRESS)
        WorkflowOrchestrator.checkout_visit(self.visit.id, actor_user=self.doc_user)
        self.visit.refresh_from_db()
        self.assertEqual(self.visit.status, PatientVisit.Status.COMPLETED)
