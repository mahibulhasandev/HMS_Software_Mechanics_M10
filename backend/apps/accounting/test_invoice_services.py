import datetime
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import connection, connections
from django.test.utils import CaptureQueriesContext
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounting.models import Invoice, InvoiceItem, InvoiceStatus
from apps.accounting.services import (
    create_visit_invoice,
    issue_invoice,
    post_consultation_to_invoice,
    post_medicine_sale_to_invoice,
    post_test_order_to_invoice,
    update_draft_invoice_discount,
)
from apps.clinic.models import Appointment, Consultation, Prescription, PrescriptionItem
from apps.core.models import (
    ApprovalStatus,
    Department,
    DepartmentType,
    Employee,
    EmployeeRole,
    EmploymentStatus,
)
from apps.diagnostic.models import DiagnosticTest, TestCategory, TestOrder, TestOrderItem
from apps.diagnostic.services import attach_test_order_to_invoice
from apps.doctors.models import Doctor, DoctorDepartment
from apps.hospitals.models import Hospital
from apps.patients.models import Patient, PatientVisit
from apps.pharmacy.models import (
    Manufacturer,
    Medicine,
    MedicineBatch,
    MedicineCategory,
    MedicineSale,
    MedicineSaleItem,
    Supplier,
)

User = get_user_model()


class AccountingInvoiceAndChargeServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-ACC-A",
            name="Accounting Hospital A",
            address="Dhaka",
            phone="01760000001",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-ACC-B",
            name="Accounting Hospital B",
            address="Sylhet",
            phone="01760000002",
        )

        cls.dept_clinical = Department.objects.create(
            hospital=cls.hospital_a,
            name="Clinical",
            department_type=DepartmentType.CLINICAL,
        )
        cls.dept_diag = Department.objects.create(
            hospital=cls.hospital_a,
            name="Diagnostic",
            department_type=DepartmentType.DIAGNOSTIC,
        )
        cls.dept_pharm = Department.objects.create(
            hospital=cls.hospital_a,
            name="Pharmacy",
            department_type=DepartmentType.PHARMACY,
        )

        cls.doc_user = User.objects.create_user(email="doc.acc@a.org", password="Password123!")
        cls.doc_emp = Employee.objects.create(
            user=cls.doc_user,
            hospital=cls.hospital_a,
            employee_id="DOC-ACC-01",
            designation="Physician",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.doc_dept = DoctorDepartment.objects.create(hospital=cls.hospital_a, name="Medicine")
        cls.doctor = Doctor.objects.create(
            hospital=cls.hospital_a,
            department=cls.doc_dept,
            employee=cls.doc_emp,
            doctor_code="DOC-ACC-1",
            first_name="Tariq",
            last_name="Khan",
            gender=Doctor.Gender.MALE,
            phone="+8801760000010",
            consultation_fee=Decimal("500.00"),
            follow_up_fee=Decimal("250.00"),
            status=Doctor.Status.ACTIVE,
        )

        cls.patient_a = Patient.objects.create(
            hospital=cls.hospital_a,
            patient_number="PAT-ACC-A1",
            first_name="Amina",
            gender="female",
            phone="01760000020",
        )
        cls.patient_b = Patient.objects.create(
            hospital=cls.hospital_b,
            patient_number="PAT-ACC-B1",
            first_name="Babar",
            gender="male",
            phone="01760000021",
        )

        cls.visit_a = PatientVisit.objects.create(
            hospital=cls.hospital_a,
            patient=cls.patient_a,
            visit_number="VIS-ACC-A1",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        cls.visit_followup = PatientVisit.objects.create(
            hospital=cls.hospital_a,
            patient=cls.patient_a,
            visit_number="VIS-ACC-A2",
            visit_type=PatientVisit.VisitType.FOLLOW_UP,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        cls.visit_b = PatientVisit.objects.create(
            hospital=cls.hospital_b,
            patient=cls.patient_b,
            visit_number="VIS-ACC-B1",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )

        # Diagnostic setup
        cls.diag_cat = TestCategory.objects.create(hospital_id=cls.hospital_a.id, name="Lab")
        cls.diag_test = DiagnosticTest.objects.create(
            hospital_id=cls.hospital_a.id,
            category=cls.diag_cat,
            name="CBC",
            test_code="CBC-ACC",
            price=Decimal("350.00"),
            turnaround_hours=4,
        )

        # Pharmacy setup
        cls.med_cat = MedicineCategory.objects.create(hospital=cls.hospital_a, name="Tablets")
        cls.med_mfg = Manufacturer.objects.create(hospital=cls.hospital_a, name="Beximco")
        cls.med_sup = Supplier.objects.create(hospital=cls.hospital_a, name="SuppA", phone="+8801760000030")
        cls.medicine = Medicine.objects.create(
            hospital=cls.hospital_a,
            category=cls.med_cat,
            manufacturer=cls.med_mfg,
            medicine_code="MED-ACC-1",
            name="Napa",
            generic_name="Paracetamol",
            medicine_type=Medicine.MedicineType.TABLET,
            strength="500mg",
            purchase_price=Decimal("1.00"),
            selling_price=Decimal("2.50"),
            reorder_level=10,
            is_active=True,
        )
        cls.batch = MedicineBatch.objects.create(
            hospital=cls.hospital_a,
            medicine=cls.medicine,
            supplier=cls.med_sup,
            batch_number="BAT-ACC-1",
            expiry_date=timezone.localdate() + datetime.timedelta(days=365),
            quantity_received=100,
            quantity_available=100,
            purchase_price=Decimal("1.00"),
            selling_price=Decimal("2.50"),
        )

    def test_visit_invoice_lifecycle_validation_and_immutability(self):
        # Cross-hospital visit rejected
        with self.assertRaises(ValidationError):
            create_visit_invoice(
                hospital_id=self.hospital_a.id,
                patient_visit_id=self.visit_b.id,
                created_by_hospital_user_id=self.doc_emp.id,
            )

        inv1 = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=self.visit_a.id,
            created_by_hospital_user_id=self.doc_emp.id,
        )
        self.assertEqual(inv1.status, InvoiceStatus.DRAFT)
        self.assertEqual(inv1.patient_id, self.patient_a.id)

        # Duplicate active invoice rejected when allow_multiple=False
        with self.assertRaises(ValidationError):
            create_visit_invoice(
                hospital_id=self.hospital_a.id,
                patient_visit_id=self.visit_a.id,
                created_by_hospital_user_id=self.doc_emp.id,
                allow_multiple=False,
            )

        # Multiple invoice succeeds when explicitly allowed
        inv2 = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=self.visit_a.id,
            created_by_hospital_user_id=self.doc_emp.id,
            allow_multiple=True,
        )
        self.assertNotEqual(inv1.id, inv2.id)

        # Attach an active line item so inv1 can be issued (empty 0-item draft invoices are rejected)
        from apps.accounting.models import InvoiceItemStatus
        from apps.accounting.rls import accounting_rls_context
        with accounting_rls_context(self.hospital_a.id):
            InvoiceItem.objects.create(
                hospital_id=self.hospital_a.id,
                invoice=inv1,
                department_id=self.dept_clinical.id,
                description="Consultation fee",
                quantity=1,
                unit_price=Decimal("100.00"),
                line_total=Decimal("100.00"),
                status=InvoiceItemStatus.ACTIVE,
            )

        # Issue invoice makes it immutable to draft editing
        issue_invoice(invoice_id=inv1.id, hospital_id=self.hospital_a.id)
        inv1.refresh_from_db()
        self.assertEqual(inv1.status, InvoiceStatus.ISSUED)
        with self.assertRaises(ValidationError):
            update_draft_invoice_discount(
                invoice_id=inv1.id,
                hospital_id=self.hospital_a.id,
                discount=Decimal("10.00"),
            )

    def test_consultation_normal_and_followup_fees_and_historical_preservation(self):
        appt_norm = Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor,
            patient=self.patient_a,
            patient_visit=self.visit_a,
            appointment_date=timezone.localdate(),
            appointment_time=datetime.time(9, 0),
            status=Appointment.Status.CHECKED_IN,
        )
        cons_norm = Consultation.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor,
            patient_visit=self.visit_a,
            appointment=appt_norm,
            complaints="Normal visit",
        )
        inv_norm = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=self.visit_a.id,
            created_by_hospital_user_id=self.doc_emp.id,
        )
        item_norm = post_consultation_to_invoice(
            consultation_id=cons_norm.id,
            invoice_id=inv_norm.id,
            department_id=self.dept_clinical.id,
        )
        inv_norm.refresh_from_db()
        self.assertEqual(item_norm.unit_price, Decimal("500.00"))
        self.assertEqual(inv_norm.subtotal, Decimal("500.00"))
        self.assertEqual(inv_norm.total, Decimal("500.00"))

        # Duplicate consultation charge rejected
        with self.assertRaises(ValidationError):
            post_consultation_to_invoice(
                consultation_id=cons_norm.id,
                invoice_id=inv_norm.id,
                department_id=self.dept_clinical.id,
            )

        # Historical price preserved when Doctor fee changes later
        self.doctor.consultation_fee = Decimal("900.00")
        self.doctor.save(update_fields=["consultation_fee"])
        item_norm.refresh_from_db()
        self.assertEqual(item_norm.line_total, Decimal("500.00"))

        # Follow-up visit uses follow_up_fee
        appt_fu = Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor,
            patient=self.patient_a,
            patient_visit=self.visit_followup,
            appointment_date=timezone.localdate(),
            appointment_time=datetime.time(10, 0),
            status=Appointment.Status.CHECKED_IN,
        )
        cons_fu = Consultation.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor,
            patient_visit=self.visit_followup,
            appointment=appt_fu,
            complaints="Follow up",
        )
        inv_fu = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=self.visit_followup.id,
            created_by_hospital_user_id=self.doc_emp.id,
        )
        item_fu = post_consultation_to_invoice(
            consultation_id=cons_fu.id,
            invoice_id=inv_fu.id,
            department_id=self.dept_clinical.id,
        )
        self.assertEqual(item_fu.unit_price, Decimal("250.00"))

    def test_diagnostic_charge_posting_validation_and_cancellation(self):
        inv = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=self.visit_a.id,
            created_by_hospital_user_id=self.doc_emp.id,
        )
        order = TestOrder.objects.create(
            hospital_id=self.hospital_a.id,
            patient=self.patient_a,
            patient_visit=self.visit_a,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        TestOrderItem.objects.create(
            hospital_id=self.hospital_a.id,
            test_order=order,
            diagnostic_test=self.diag_test,
            price_at_order=Decimal("350.00"),
            status=TestOrderItem.Status.ORDERED,
        )
        TestOrderItem.objects.create(
            hospital_id=self.hospital_a.id,
            test_order=order,
            diagnostic_test=self.diag_test,
            price_at_order=Decimal("350.00"),
            status=TestOrderItem.Status.CANCELLED,
        )

        updated_inv, items = attach_test_order_to_invoice(order, inv.id, self.dept_diag.id)
        self.assertEqual(len(items), 1)
        self.assertEqual(updated_inv.total, Decimal("350.00"))

        repeated_inv, repeated_items = post_test_order_to_invoice(
            test_order=order, invoice_id=inv.id, department_id=self.dept_diag.id
        )
        self.assertEqual(repeated_items, [])
        self.assertEqual(repeated_inv.total, Decimal("350.00"))

        # Posting same TestOrderItem to another invoice rejected
        inv2 = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=self.visit_a.id,
            created_by_hospital_user_id=self.doc_emp.id,
            allow_multiple=True,
        )
        with self.assertRaises(ValidationError):
            post_test_order_to_invoice(test_order=order, invoice_id=inv2.id, department_id=self.dept_diag.id)

        # Cross-hospital invoice rejected
        inv_b = create_visit_invoice(
            hospital_id=self.hospital_b.id,
            patient_visit_id=self.visit_b.id,
            created_by_hospital_user_id=uuid.uuid4(),
        )
        with self.assertRaises(ValidationError):
            post_test_order_to_invoice(test_order=order, invoice_id=inv_b.id, department_id=self.dept_diag.id)

    def test_manual_diagnostic_item_is_rejected_from_invoice(self):
        invoice = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=self.visit_a.id,
            created_by_hospital_user_id=self.doc_emp.id,
        )
        order = TestOrder.objects.create(
            hospital_id=self.hospital_a.id,
            patient=self.patient_a,
            patient_visit=self.visit_a,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        TestOrderItem.objects.create(
            hospital_id=self.hospital_a.id,
            test_order=order,
            manual_test_name="Manual blood culture",
            price_at_order=None,
            status=TestOrderItem.Status.ORDERED,
        )

        with self.assertRaisesMessage(ValidationError, "Manual diagnostic test items"):
            post_test_order_to_invoice(
                test_order=order,
                invoice_id=invoice.id,
                department_id=self.dept_diag.id,
            )
        invoice.refresh_from_db()
        self.assertEqual(invoice.total, Decimal("0.00"))
        self.assertEqual(invoice.items.count(), 0)

    def test_postgres_diagnostic_item_lock_targets_only_item_row(self):
        if connection.vendor != "postgresql":
            self.skipTest("PostgreSQL-specific FOR UPDATE behavior")

        order = TestOrder.objects.create(
            hospital_id=self.hospital_a.id,
            patient=self.patient_a,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        item = TestOrderItem.objects.create(
            hospital_id=self.hospital_a.id,
            test_order=order,
            diagnostic_test=self.diag_test,
            price_at_order=Decimal("350.00"),
        )
        queryset = (
            TestOrderItem.objects.select_for_update(of=("self",))
            .select_related("diagnostic_test")
            .filter(pk=item.pk)
        )
        with CaptureQueriesContext(connection) as queries:
            locked_item = list(queryset)[0]

        self.assertEqual(locked_item.pk, item.pk)
        select_sql = next(q["sql"] for q in queries.captured_queries if "FOR UPDATE" in q["sql"])
        self.assertIn('FOR UPDATE OF "test_order_items"', select_sql)

    def test_test_order_attachment_scopes_diagnostic_lock_outside_accounting_role(self):
        if connection.vendor != "postgresql":
            self.skipTest("PostgreSQL role and row-lock behavior")

        invoice = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=self.visit_a.id,
            created_by_hospital_user_id=self.doc_emp.id,
        )
        order = TestOrder.objects.create(
            hospital_id=self.hospital_a.id,
            patient=self.patient_a,
            patient_visit=self.visit_a,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        TestOrderItem.objects.create(
            hospital_id=self.hospital_a.id,
            test_order=order,
            diagnostic_test=self.diag_test,
            price_at_order=Decimal("350.00"),
        )

        with CaptureQueriesContext(connection) as queries:
            updated_invoice, created_items = post_test_order_to_invoice(
                test_order=order,
                invoice_id=invoice.id,
                department_id=self.dept_diag.id,
            )

        self.assertEqual(len(created_items), 1)
        self.assertEqual(updated_invoice.total, Decimal("350.00"))

        role_active = False
        statement_roles = []
        for query in queries.captured_queries:
            sql = query["sql"]
            if "SET LOCAL ROLE hms_app" in sql:
                role_active = True
            elif "RESET ROLE" in sql:
                role_active = False
            statement_roles.append((sql, role_active))

        invoice_lock = next(
            index for index, (sql, active) in enumerate(statement_roles)
            if 'FROM "invoices"' in sql and "FOR UPDATE" in sql
        )
        item_lock = next(
            index for index, (sql, active) in enumerate(statement_roles)
            if 'FROM "test_order_items"' in sql and "FOR UPDATE OF " in sql
        )
        invoice_item_queries = [
            active for sql, active in statement_roles
            if '"invoice_items"' in sql
        ]
        self.assertTrue(statement_roles[invoice_lock][1])
        self.assertFalse(statement_roles[item_lock][1])
        self.assertLess(invoice_lock, item_lock)
        self.assertTrue(invoice_item_queries)
        self.assertTrue(all(invoice_item_queries))
        self.assertFalse(any(
            active and ('"test_order_items"' in sql or '"diagnostic_tests"' in sql)
            for sql, active in statement_roles
        ))

    def test_pharmacy_charge_posting_and_validations(self):
        cons = Consultation.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor,
            patient_visit=self.visit_a,
            complaints="Rx needed",
            status=Consultation.Status.COMPLETED,
        )
        rx = Prescription.objects.create(hospital=self.hospital_a, consultation=cons)
        rx_item = PrescriptionItem.objects.create(
            hospital=self.hospital_a,
            prescription=rx,
            medicine_id=self.medicine.id,
            dosage="500mg",
            frequency="TID",
            duration_days=3,
            quantity=10,
        )
        inv = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=self.visit_a.id,
            created_by_hospital_user_id=self.doc_emp.id,
        )

        # Draft sale rejected
        draft_sale = MedicineSale.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            prescription=rx,
            sale_number="SALE-DRAFT-01",
            sale_date=timezone.now(),
            subtotal=Decimal("25.00"),
            total_amount=Decimal("25.00"),
            status=MedicineSale.Status.DRAFT,
        )
        MedicineSaleItem.objects.create(
            hospital=self.hospital_a,
            sale=draft_sale,
            batch=self.batch,
            prescription_item=rx_item,
            quantity=10,
            unit_price=Decimal("2.50"),
            total_price=Decimal("25.00"),
        )
        with self.assertRaises(ValidationError):
            post_medicine_sale_to_invoice(
                medicine_sale_id=draft_sale.id,
                invoice_id=inv.id,
                department_id=self.dept_pharm.id,
            )

        # Completed sale succeeds
        draft_sale.status = MedicineSale.Status.COMPLETED
        draft_sale.save(update_fields=["status"])
        updated_inv, posted = post_medicine_sale_to_invoice(
            medicine_sale_id=draft_sale.id,
            invoice_id=inv.id,
            department_id=self.dept_pharm.id,
        )
        self.assertEqual(len(posted), 1)
        self.assertEqual(updated_inv.total, Decimal("25.00"))
        draft_sale.refresh_from_db()
        self.assertEqual(draft_sale.invoice_id, inv.id)

        # Duplicate posting rejected
        with self.assertRaises(ValidationError):
            post_medicine_sale_to_invoice(
                medicine_sale_id=draft_sale.id,
                invoice_id=inv.id,
                department_id=self.dept_pharm.id,
            )

        # Cross-hospital invoice rejected
        inv_b = create_visit_invoice(
            hospital_id=self.hospital_b.id,
            patient_visit_id=self.visit_b.id,
            created_by_hospital_user_id=uuid.uuid4(),
        )
        with self.assertRaises(ValidationError):
            post_medicine_sale_to_invoice(
                medicine_sale_id=draft_sale.id,
                invoice_id=inv_b.id,
                department_id=self.dept_pharm.id,
            )

    def test_f1_issued_and_paid_invoices_reject_diagnostic_charges_and_allow_supplementary_draft(self):
        inv = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=self.visit_a.id,
            created_by_hospital_user_id=self.doc_emp.id,
        )
        order = TestOrder.objects.create(
            hospital_id=self.hospital_a.id,
            patient=self.patient_a,
            patient_visit=self.visit_a,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        TestOrderItem.objects.create(
            hospital_id=self.hospital_a.id,
            test_order=order,
            diagnostic_test=self.diag_test,
            price_at_order=Decimal("350.00"),
            status=TestOrderItem.Status.ORDERED,
        )

        # Attach an active line item before issuing (empty 0-item draft invoices are rejected)
        from apps.accounting.models import InvoiceItemStatus
        from apps.accounting.rls import accounting_rls_context
        with accounting_rls_context(self.hospital_a.id):
            InvoiceItem.objects.create(
                hospital_id=self.hospital_a.id,
                invoice=inv,
                department_id=self.dept_clinical.id,
                description="Initial clinical fee",
                quantity=1,
                unit_price=Decimal("100.00"),
                line_total=Decimal("100.00"),
                status=InvoiceItemStatus.ACTIVE,
            )

        # Issue invoice -> total becomes 100.00, diagnostic posting rejected
        issue_invoice(invoice_id=inv.id, hospital_id=self.hospital_a.id)
        with self.assertRaises(ValidationError):
            post_test_order_to_invoice(test_order=order, invoice_id=inv.id, department_id=self.dept_diag.id)
        inv.refresh_from_db()
        self.assertEqual(inv.total, Decimal("100.00"))
        self.assertEqual(inv.items.count(), 1)

        # Mark PAID -> diagnostic posting also rejected
        inv.status = InvoiceStatus.PAID
        inv.save(update_fields=["status"])
        with self.assertRaises(ValidationError):
            attach_test_order_to_invoice(order, inv.id, self.dept_diag.id)
        inv.refresh_from_db()
        self.assertEqual(inv.total, Decimal("100.00"))
        self.assertEqual(inv.items.count(), 1)

        # Explicit supplementary DRAFT invoice accepts the diagnostic charge
        supp_inv = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=self.visit_a.id,
            created_by_hospital_user_id=self.doc_emp.id,
            allow_multiple=True,
        )
        updated_supp, items = post_test_order_to_invoice(
            test_order=order, invoice_id=supp_inv.id, department_id=self.dept_diag.id
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(updated_supp.total, Decimal("350.00"))

    def test_l4_1_zero_total_invoice_policy_and_pharmacy_discount_propagation(self):
        from apps.accounting.models import InvoiceItemStatus
        from apps.accounting.rls import accounting_rls_context
        from apps.accounting.services import _is_visit_billing_settled
        from apps.workflow.models import WorkflowInstance, WorkflowTask
        from apps.workflow.services import WorkflowOrchestrator

        # 1. Empty 0-item DRAFT invoice cannot be issued
        empty_visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L41-EMPTY",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        empty_inv = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=empty_visit.id,
            created_by_hospital_user_id=self.doc_emp.id,
        )
        with self.assertRaises(ValidationError):
            issue_invoice(invoice_id=empty_inv.id, hospital_id=self.hospital_a.id)
        empty_inv.refresh_from_db()
        self.assertEqual(empty_inv.status, InvoiceStatus.DRAFT)

        # 2. 100%-discounted zero-total invoice WITH active item settles directly to PAID
        #    and completes BILLING_SETTLEMENT task so checkout is not blocked
        free_visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L41-FREE",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        wf = WorkflowOrchestrator.ensure_workflow_for_visit(free_visit)
        billing_task, _ = WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type=DepartmentType.ACCOUNTING,
            task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT,
            idempotency_key=f"billing_settlement:{free_visit.id}",
            title="Billing Settlement",
            is_required=True,
            initial_status=WorkflowTask.Status.READY,
        )
        free_inv = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=free_visit.id,
            created_by_hospital_user_id=self.doc_emp.id,
        )
        with accounting_rls_context(self.hospital_a.id):
            InvoiceItem.objects.create(
                hospital_id=self.hospital_a.id,
                invoice=free_inv,
                department_id=self.dept_clinical.id,
                description="Waived consult",
                quantity=1,
                unit_price=Decimal("200.00"),
                line_total=Decimal("200.00"),
                status=InvoiceItemStatus.ACTIVE,
            )
        update_draft_invoice_discount(
            invoice_id=free_inv.id,
            hospital_id=self.hospital_a.id,
            discount=Decimal("200.00"),
        )
        issued_free = issue_invoice(invoice_id=free_inv.id, hospital_id=self.hospital_a.id)
        self.assertEqual(issued_free.status, InvoiceStatus.PAID)
        self.assertEqual(issued_free.total, Decimal("0.00"))
        with accounting_rls_context(self.hospital_a.id):
            self.assertTrue(_is_visit_billing_settled(self.hospital_a.id, free_visit.id))
        billing_task.refresh_from_db()
        self.assertEqual(billing_task.status, WorkflowTask.Status.COMPLETED)

        # 3. MedicineSale.discount propagates accurately to Invoice
        disc_visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L41-DISC",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        disc_cons = Consultation.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor,
            patient_visit=disc_visit,
            status=Consultation.Status.COMPLETED,
        )
        disc_rx = Prescription.objects.create(hospital=self.hospital_a, consultation=disc_cons)
        disc_sale = MedicineSale.objects.create(
            hospital=self.hospital_a,
            prescription=disc_rx,
            patient=self.patient_a,
            sale_number="SALE-L41-DISC-1",
            sale_date=timezone.now(),
            subtotal=Decimal("50.00"),
            discount=Decimal("10.00"),
            total_amount=Decimal("40.00"),
            status=MedicineSale.Status.COMPLETED,
        )
        MedicineSaleItem.objects.create(
            hospital=self.hospital_a,
            sale=disc_sale,
            batch=self.batch,
            quantity=20,
            unit_price=Decimal("2.50"),
            total_price=Decimal("50.00"),
        )
        disc_inv = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=disc_visit.id,
            created_by_hospital_user_id=self.doc_emp.id,
        )
        updated_inv, _ = post_medicine_sale_to_invoice(
            medicine_sale_id=disc_sale.id,
            invoice_id=disc_inv.id,
            department_id=self.dept_pharm.id,
        )
        self.assertEqual(updated_inv.subtotal, Decimal("50.00"))
        self.assertEqual(updated_inv.discount, Decimal("10.00"))
        self.assertEqual(updated_inv.total, Decimal("40.00"))

        # 4. Excessive discount > sale items subtotal is rejected
        bad_sale = MedicineSale.objects.create(
            hospital=self.hospital_a,
            prescription=disc_rx,
            patient=self.patient_a,
            sale_number="SALE-L41-DISC-BAD",
            sale_date=timezone.now(),
            subtotal=Decimal("25.00"),
            discount=Decimal("30.00"),
            total_amount=Decimal("0.00"),
            status=MedicineSale.Status.COMPLETED,
        )
        MedicineSaleItem.objects.create(
            hospital=self.hospital_a,
            sale=bad_sale,
            batch=self.batch,
            quantity=10,
            unit_price=Decimal("2.50"),
            total_price=Decimal("25.00"),
        )
        bad_inv = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=disc_visit.id,
            created_by_hospital_user_id=self.doc_emp.id,
            allow_multiple=True,
        )
        with self.assertRaises(ValidationError):
            post_medicine_sale_to_invoice(
                medicine_sale_id=bad_sale.id,
                invoice_id=bad_inv.id,
                department_id=self.dept_pharm.id,
            )

    def test_f2_walkin_consultation_duplicate_rejected_across_same_and_different_invoices(self):
        walkin_cons = Consultation.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor,
            patient_visit=self.visit_a,
            appointment=None,
            complaints="Walk-in fever",
        )
        inv1 = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=self.visit_a.id,
            created_by_hospital_user_id=self.doc_emp.id,
        )
        item = post_consultation_to_invoice(
            consultation_id=walkin_cons.id,
            invoice_id=inv1.id,
            department_id=self.dept_clinical.id,
        )
        self.assertEqual(item.consultation_id, walkin_cons.id)
        self.assertIsNone(item.appointment_id)

        # Duplicate on same invoice rejected
        with self.assertRaises(ValidationError):
            post_consultation_to_invoice(
                consultation_id=walkin_cons.id,
                invoice_id=inv1.id,
                department_id=self.dept_clinical.id,
            )

        # Duplicate on another supplementary invoice also rejected
        inv2 = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=self.visit_a.id,
            created_by_hospital_user_id=self.doc_emp.id,
            allow_multiple=True,
        )
        with self.assertRaises(ValidationError):
            post_consultation_to_invoice(
                consultation_id=walkin_cons.id,
                invoice_id=inv2.id,
                department_id=self.dept_clinical.id,
            )


class AccountingChargeConcurrencyTests(TransactionTestCase):
    """
    PostgreSQL concurrency tests for duplicate charge posting and total recalculation.
    Uses custom _fixture_teardown so the unconditional `transactions` TRUNCATE trigger
    remains untouched in production and tests.
    """

    def _fixture_teardown(self):
        InvoiceItem.objects.all().delete()
        Invoice.objects.all().delete()
        MedicineSaleItem.objects.all().delete()
        MedicineSale.objects.all().delete()
        MedicineBatch.objects.all().delete()
        Medicine.objects.all().delete()
        Supplier.objects.all().delete()
        Manufacturer.objects.all().delete()
        MedicineCategory.objects.all().delete()
        PrescriptionItem.objects.all().delete()
        Prescription.objects.all().delete()
        Consultation.objects.all().delete()
        Appointment.objects.all().delete()
        PatientVisit.objects.all().delete()
        Patient.objects.all().delete()
        Doctor.objects.all().delete()
        DoctorDepartment.objects.all().delete()
        Employee.objects.all().delete()
        User.objects.all().delete()
        Department.objects.all().delete()
        Hospital.objects.all().delete()

    def setUp(self):
        self.hospital = Hospital.objects.create(
            registration_number="HOSP-ACC-TX",
            name="Accounting TX Hospital",
            address="Dhaka",
            phone="01760000901",
        )
        self.dept_clinical = Department.objects.create(
            hospital=self.hospital, name="Clinical TX", department_type=DepartmentType.CLINICAL
        )
        self.dept_pharm = Department.objects.create(
            hospital=self.hospital, name="Pharmacy TX", department_type=DepartmentType.PHARMACY
        )
        self.doc_user = User.objects.create_user(email="doc.acctx@a.org", password="Password123!")
        self.doc_emp = Employee.objects.create(
            user=self.doc_user, hospital=self.hospital, employee_id="DOC-ACCTX",
            designation="Physician", role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED, employment_status=EmploymentStatus.ACTIVE,
        )
        self.doc_dept = DoctorDepartment.objects.create(hospital=self.hospital, name="Medicine TX")
        self.doctor = Doctor.objects.create(
            hospital=self.hospital, department=self.doc_dept, employee=self.doc_emp,
            doctor_code="D-ACCTX", first_name="Doc", last_name="TX",
            gender=Doctor.Gender.MALE, phone="+8801760000902",
            consultation_fee=Decimal("400.00"), status=Doctor.Status.ACTIVE,
        )
        self.patient = Patient.objects.create(
            hospital=self.hospital, patient_number="PAT-ACCTX",
            first_name="Salma", gender="female", phone="01760000903",
        )
        self.visit = PatientVisit.objects.create(
            hospital=self.hospital, patient=self.patient, visit_number="VIS-ACCTX-01",
            visit_type=PatientVisit.VisitType.OPD, visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        self.appt = Appointment.objects.create(
            hospital=self.hospital, doctor=self.doctor, patient=self.patient,
            patient_visit=self.visit, appointment_date=timezone.localdate(),
            appointment_time=datetime.time(12, 0), status=Appointment.Status.CHECKED_IN,
        )
        self.cons = Consultation.objects.create(
            hospital=self.hospital, doctor=self.doctor, patient_visit=self.visit,
            appointment=self.appt, complaints="TX consult",
            status=Consultation.Status.COMPLETED,
        )
        self.invoice = create_visit_invoice(
            hospital_id=self.hospital.id,
            patient_visit_id=self.visit.id,
            created_by_hospital_user_id=self.doc_emp.id,
        )

    def test_concurrent_duplicate_consultation_charge_posts_once(self):
        barrier = threading.Barrier(2)

        def post_charge():
            try:
                barrier.wait(timeout=10)
                return post_consultation_to_invoice(
                    consultation_id=self.cons.id,
                    invoice_id=self.invoice.id,
                    department_id=self.dept_clinical.id,
                )
            except ValidationError as exc:
                return exc
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: post_charge(), range(2)))

        successes = [r for r in results if isinstance(r, InvoiceItem)]
        failures = [r for r in results if isinstance(r, ValidationError)]
        self.assertEqual(len(successes), 1)
        self.assertEqual(len(failures), 1)
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.subtotal, Decimal("400.00"))
        self.assertEqual(self.invoice.total, Decimal("400.00"))

    def test_concurrent_consultation_and_pharmacy_charge_recalculation(self):
        med_cat = MedicineCategory.objects.create(hospital=self.hospital, name="CatTX")
        med_mfg = Manufacturer.objects.create(hospital=self.hospital, name="MfgTX")
        med_sup = Supplier.objects.create(hospital=self.hospital, name="SupTX", phone="+8801760000909")
        med = Medicine.objects.create(
            hospital=self.hospital, category=med_cat, manufacturer=med_mfg,
            medicine_code="MED-TX", name="MedTX", generic_name="GenTX",
            medicine_type=Medicine.MedicineType.TABLET, strength="500mg",
            purchase_price=Decimal("5.00"), selling_price=Decimal("10.00"),
            reorder_level=5, is_active=True,
        )
        batch = MedicineBatch.objects.create(
            hospital=self.hospital, medicine=med, supplier=med_sup,
            batch_number="BAT-TX", expiry_date=timezone.localdate() + datetime.timedelta(days=100),
            quantity_received=50, quantity_available=50,
            purchase_price=Decimal("5.00"), selling_price=Decimal("10.00"),
        )
        rx = Prescription.objects.create(hospital=self.hospital, consultation=self.cons)
        rx_item = PrescriptionItem.objects.create(
            hospital=self.hospital, prescription=rx, medicine_id=med.id,
            dosage="500mg", frequency="OD", duration_days=5, quantity=5,
        )
        sale = MedicineSale.objects.create(
            hospital=self.hospital, patient=self.patient, prescription=rx,
            sale_number="SALE-TX-01", sale_date=timezone.now(),
            subtotal=Decimal("50.00"), total_amount=Decimal("50.00"),
            status=MedicineSale.Status.COMPLETED,
        )
        MedicineSaleItem.objects.create(
            hospital=self.hospital, sale=sale, batch=batch, prescription_item=rx_item,
            quantity=5, unit_price=Decimal("10.00"), total_price=Decimal("50.00"),
        )

        barrier = threading.Barrier(2)

        def post_consult():
            try:
                barrier.wait(timeout=10)
                return post_consultation_to_invoice(
                    consultation_id=self.cons.id,
                    invoice_id=self.invoice.id,
                    department_id=self.dept_clinical.id,
                )
            finally:
                connections.close_all()

        def post_pharm():
            try:
                barrier.wait(timeout=10)
                return post_medicine_sale_to_invoice(
                    medicine_sale_id=sale.id,
                    invoice_id=self.invoice.id,
                    department_id=self.dept_pharm.id,
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            fc = executor.submit(post_consult)
            fp = executor.submit(post_pharm)
            fc.result()
            fp.result()

        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.subtotal, Decimal("450.00"))
        self.assertEqual(self.invoice.total, Decimal("450.00"))

    def test_concurrent_walkin_consultation_duplicate_charge_posts_once(self):
        walkin_visit = PatientVisit.objects.create(
            hospital=self.hospital,
            patient=self.patient,
            visit_number="VIS-ACCTX-WALKIN",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        walkin_cons = Consultation.objects.create(
            hospital=self.hospital,
            doctor=self.doctor,
            patient_visit=walkin_visit,
            appointment=None,
            complaints="Concurrent walk-in",
            status=Consultation.Status.COMPLETED,
        )
        walkin_invoice = create_visit_invoice(
            hospital_id=self.hospital.id,
            patient_visit_id=walkin_visit.id,
            created_by_hospital_user_id=self.doc_emp.id,
        )

        barrier = threading.Barrier(2)

        def post_walkin():
            try:
                barrier.wait(timeout=10)
                return post_consultation_to_invoice(
                    consultation_id=walkin_cons.id,
                    invoice_id=walkin_invoice.id,
                    department_id=self.dept_clinical.id,
                )
            except ValidationError as exc:
                return exc
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: post_walkin(), range(2)))

        successes = [r for r in results if isinstance(r, InvoiceItem)]
        failures = [r for r in results if isinstance(r, ValidationError)]
        self.assertEqual(len(successes), 1)
        self.assertEqual(len(failures), 1)
        walkin_invoice.refresh_from_db()
        self.assertEqual(walkin_invoice.total, Decimal("400.00"))
