
import uuid
from contextlib import contextmanager

from decimal import Decimal
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounting.models import Account, Invoice, InvoiceItem, InvoiceItemStatus, InvoiceStatus


class RLSSecurityTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.hospital_a = uuid.uuid4()
        cls.hospital_b = uuid.uuid4()

        # Grant permissions in Django's temporary test database.
        with connection.cursor() as cursor:
            cursor.execute(
                "GRANT USAGE ON SCHEMA public TO hms_app"
            )
            cursor.execute(
                "GRANT SELECT, INSERT, UPDATE "
                "ON accounts TO hms_app"
            )

        cls.account_a = Account.objects.create(
            hospital_id=cls.hospital_a,
            name="RLS_TEST_A",
            account_type="cash",
            account_number="TEST-A",
            opening_balance=0,
            is_active=True,
        )

        cls.account_b = Account.objects.create(
            hospital_id=cls.hospital_b,
            name="RLS_TEST_B",
            account_type="cash",
            account_number="TEST-B",
            opening_balance=0,
            is_active=True,
        )

    @contextmanager
    def as_hospital(self, hospital_id=None):
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL ROLE hms_app")
                    cursor.execute(
                        "SELECT set_config("
                        "'app.hospital_id', %s, true)",
                        [str(hospital_id) if hospital_id else ""],
                    )
                yield
        finally:
            with connection.cursor() as cursor:
                cursor.execute("RESET ROLE")

    def visible_accounts(self):
        return set(
            Account.objects.filter(
                name__startswith="RLS_TEST_"
            ).values_list("name", flat=True)
        )

    def test_no_hospital_context(self):
        with self.as_hospital():
            self.assertEqual(self.visible_accounts(), set())

    def test_hospital_a_isolation(self):
        with self.as_hospital(self.hospital_a):
            self.assertEqual(
                self.visible_accounts(),
                {"RLS_TEST_A"},
            )

    def test_hospital_b_isolation(self):
        with self.as_hospital(self.hospital_b):
            self.assertEqual(
                self.visible_accounts(),
                {"RLS_TEST_B"},
            )

    def test_cross_hospital_insert_blocked(self):
        with self.as_hospital(self.hospital_a):
            with self.assertRaises(DatabaseError):
                with transaction.atomic():
                    Account.objects.create(
                        hospital_id=self.hospital_b,
                        name="RLS_TEST_BLOCKED",
                        account_type="cash",
                        account_number="BLOCKED",
                        opening_balance=0,
                        is_active=True,
                    )

    def test_cross_hospital_update_blocked(self):
        with self.as_hospital(self.hospital_a):
            with self.assertRaises(DatabaseError):
                with transaction.atomic():
                    Account.objects.filter(
                        pk=self.account_a.pk
                    ).update(
                        hospital_id=self.hospital_b
                    )

    def test_cross_hospital_composite_fk_insert_rejected(self):
        invoice_a = Invoice.objects.create(
            hospital_id=self.hospital_a,
            created_by_hospital_user_id=uuid.uuid4(),
            invoice_number="INV-RLS-A1",
            subtotal=Decimal("100.00"),
            discount=Decimal("0.00"),
            total=Decimal("100.00"),
            amount_paid=Decimal("0.00"),
            status=InvoiceStatus.DRAFT,
            issued_at=timezone.now(),
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                InvoiceItem.objects.create(
                    hospital_id=self.hospital_b,
                    invoice=invoice_a,
                    department_id=uuid.uuid4(),
                    description="Cross-hospital item should fail composite FK",
                    quantity=1,
                    unit_price=Decimal("100.00"),
                    line_total=Decimal("100.00"),
                    status=InvoiceItemStatus.ACTIVE,
                )

    def test_invoice_rls_isolation_under_hms_app(self):
        Invoice.objects.create(
            hospital_id=self.hospital_a,
            created_by_hospital_user_id=uuid.uuid4(),
            invoice_number="INV-ISO-A",
            subtotal=Decimal("50.00"),
            discount=Decimal("0.00"),
            total=Decimal("50.00"),
            amount_paid=Decimal("0.00"),
            status=InvoiceStatus.ISSUED,
            issued_at=timezone.now(),
        )
        Invoice.objects.create(
            hospital_id=self.hospital_b,
            created_by_hospital_user_id=uuid.uuid4(),
            invoice_number="INV-ISO-B",
            subtotal=Decimal("75.00"),
            discount=Decimal("0.00"),
            total=Decimal("75.00"),
            amount_paid=Decimal("0.00"),
            status=InvoiceStatus.ISSUED,
            issued_at=timezone.now(),
        )

        with self.as_hospital():
            self.assertEqual(Invoice.objects.count(), 0)

        with self.as_hospital(self.hospital_a):
            nums = set(Invoice.objects.values_list("invoice_number", flat=True))
            self.assertEqual(nums, {"INV-ISO-A"})

        with self.as_hospital(self.hospital_b):
            nums = set(Invoice.objects.values_list("invoice_number", flat=True))
            self.assertEqual(nums, {"INV-ISO-B"})

    def test_truncate_blocked_when_transactions_empty(self):
        with self.assertRaisesMessage(DatabaseError, "Transactions are append-only"):
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("TRUNCATE TABLE transactions")


class AccountingRuntimeRLSEnforcementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from apps.hospitals.models import Hospital

        cls.hosp_a = Hospital.objects.create(
            registration_number="HOSP-RLS-A",
            name="RLS Hosp A",
            address="Dhaka",
            phone="01770000001",
        )
        cls.hosp_b = Hospital.objects.create(
            registration_number="HOSP-RLS-B",
            name="RLS Hosp B",
            address="Sylhet",
            phone="01770000002",
        )
        cls.inv_a = Invoice.objects.create(
            hospital_id=cls.hosp_a.id,
            created_by_hospital_user_id=uuid.uuid4(),
            invoice_number="INV-RT-A1",
            subtotal=Decimal("100.00"),
            discount=Decimal("0.00"),
            total=Decimal("100.00"),
            amount_paid=Decimal("0.00"),
            status=InvoiceStatus.DRAFT,
            issued_at=timezone.now(),
        )
        cls.inv_b = Invoice.objects.create(
            hospital_id=cls.hosp_b.id,
            created_by_hospital_user_id=uuid.uuid4(),
            invoice_number="INV-RT-B1",
            subtotal=Decimal("200.00"),
            discount=Decimal("0.00"),
            total=Decimal("200.00"),
            amount_paid=Decimal("0.00"),
            status=InvoiceStatus.DRAFT,
            issued_at=timezone.now(),
        )

    def test_hms_app_role_is_not_superuser_and_cannot_bypass_rls(self):
        with connection.cursor() as cur:
            cur.execute(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'hms_app'"
            )
            rolsuper, rolbypassrls = cur.fetchone()
        self.assertFalse(rolsuper)
        self.assertFalse(rolbypassrls)

    def test_runtime_rls_context_isolates_select_insert_update_delete(self):
        from apps.accounting.rls import accounting_rls_context

        with transaction.atomic():
            with accounting_rls_context(self.hosp_a.id):
                # 1. Own records visible
                visible = set(Invoice.objects.values_list("invoice_number", flat=True))
                self.assertEqual(visible, {"INV-RT-A1"})

                # 2. Cannot SELECT Hospital B
                self.assertFalse(Invoice.objects.filter(pk=self.inv_b.pk).exists())

                # 3. Cannot UPDATE Hospital B
                updated = Invoice.objects.filter(pk=self.inv_b.pk).update(discount=Decimal("5.00"))
                self.assertEqual(updated, 0)

                # 4. Cannot INSERT for Hospital B
                with self.assertRaises(DatabaseError):
                    with transaction.atomic():
                        Invoice.objects.create(
                            hospital_id=self.hosp_b.id,
                            created_by_hospital_user_id=uuid.uuid4(),
                            invoice_number="INV-RT-BAD",
                            subtotal=Decimal("10.00"),
                            discount=Decimal("0.00"),
                            total=Decimal("10.00"),
                            amount_paid=Decimal("0.00"),
                            status=InvoiceStatus.DRAFT,
                            issued_at=timezone.now(),
                        )

                # 5. Cannot DELETE Hospital B (ORM collector sees 0 rows; raw SQL DELETE denied by privilege)
                deleted_count, _ = Invoice.objects.filter(pk=self.inv_b.pk).delete()
                self.assertEqual(deleted_count, 0)
                with self.assertRaises(DatabaseError):
                    with transaction.atomic():
                        with connection.cursor() as cur:
                            cur.execute("DELETE FROM invoices WHERE id = %s", [self.inv_b.id])

        # 6. Role & app.hospital_id reset after exiting context
        with connection.cursor() as cur:
            cur.execute("SELECT current_user, NULLIF(current_setting('app.hospital_id', true), '')")
            role_after, tenant_after = cur.fetchone()
        self.assertNotEqual(role_after, "hms_app")
        self.assertIsNone(tenant_after)

    def test_missing_and_invalid_tenant_context_fail_closed(self):
        from rest_framework.exceptions import ValidationError
        from apps.accounting.rls import accounting_rls_context

        with transaction.atomic():
            with self.assertRaises(ValidationError):
                with accounting_rls_context(None):
                    pass
            with self.assertRaises(ValidationError):
                with accounting_rls_context("not-a-uuid"):
                    pass

    def test_nested_atomic_preserves_same_tenant_and_rejects_mismatch(self):
        from rest_framework.exceptions import ValidationError
        from apps.accounting.rls import accounting_rls_context

        with transaction.atomic():
            with accounting_rls_context(self.hosp_a.id):
                with transaction.atomic():
                    with accounting_rls_context(self.hosp_a.id):
                        self.assertEqual(
                            set(Invoice.objects.values_list("invoice_number", flat=True)),
                            {"INV-RT-A1"},
                        )
                    with self.assertRaises(ValidationError):
                        with accounting_rls_context(self.hosp_b.id):
                            pass
                # Outer context still intact
                self.assertEqual(
                    set(Invoice.objects.values_list("invoice_number", flat=True)),
                    {"INV-RT-A1"},
                )

    def test_diagnostic_services_execute_invoice_item_queries_under_hms_app(self):
        from unittest.mock import patch
        from apps.accounting.rls import accounting_rls_context
        from apps.diagnostic.models import DiagnosticReport, DiagnosticTest, TestCategory, TestOrder, TestOrderItem
        from apps.diagnostic.services import sync_report_release_for_order, sync_reports_for_invoice
        from apps.patients.models import Patient

        patient_a = Patient.objects.create(
            hospital=self.hosp_a,
            patient_number="PAT-RLS-D1",
            first_name="Diag",
            gender="male",
            phone="01770000099",
        )
        cat = TestCategory.objects.create(hospital_id=self.hosp_a.id, name="RLS Cat")
        test = DiagnosticTest.objects.create(
            hospital_id=self.hosp_a.id, category=cat,
            name="RLS Test", test_code="RLS-T1", price=Decimal("100.00"), turnaround_hours=4,
        )
        order = TestOrder.objects.create(
            hospital_id=self.hosp_a.id, patient=patient_a, source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        order_item = TestOrderItem.objects.create(
            hospital_id=self.hosp_a.id, test_order=order, diagnostic_test=test, price_at_order=Decimal("100.00"),
        )
        report = DiagnosticReport.objects.create(
            hospital_id=self.hosp_a.id, test_order=order,
            report_number="RPT-RLS-01", status=DiagnosticReport.Status.VERIFIED, verified_at=timezone.now(),
        )
        InvoiceItem.objects.create(
            hospital_id=self.hosp_a.id, invoice=self.inv_a, department_id=uuid.uuid4(),
            test_order_item_id=order_item.id, description="RLS Test",
            quantity=1, unit_price=Decimal("100.00"), line_total=Decimal("100.00"), status=InvoiceItemStatus.ACTIVE,
        )
        self.inv_a.amount_paid = Decimal("100.00")
        self.inv_a.status = InvoiceStatus.PAID
        self.inv_a.save(update_fields=["amount_paid", "status"])

        observed_states = []
        orig_ctx = accounting_rls_context

        def spy_ctx(hospital_id):
            cm = orig_ctx(hospital_id)
            class _Wrapper:
                def __enter__(self_inner):
                    val = cm.__enter__()
                    with connection.cursor() as cur:
                        cur.execute("SELECT current_user, current_setting('app.hospital_id', true)")
                        observed_states.append(cur.fetchone())
                    return val
                def __exit__(self_inner, exc_type, exc, tb):
                    return cm.__exit__(exc_type, exc, tb)
            return _Wrapper()

        with patch("apps.diagnostic.services.accounting_rls_context", side_effect=spy_ctx):
            updated = sync_reports_for_invoice(self.inv_a.id, self.hosp_a.id)

        self.assertEqual(len(updated), 1)
        report.refresh_from_db()
        self.assertIsNotNone(report.released_at)
        self.assertTrue(len(observed_states) >= 2)
        for role, tenant in observed_states:
            self.assertEqual(role, "hms_app")
            self.assertEqual(tenant, str(self.hosp_a.id))

        # Cross-hospital sync_reports_for_invoice sees 0 items for inv_a under hosp_b
        self.assertEqual(sync_reports_for_invoice(self.inv_a.id, self.hosp_b.id), [])

    def test_post_consultation_performs_no_unprotected_invoice_lookup(self):
        from apps.accounting.services import create_visit_invoice, post_consultation_to_invoice
        from apps.clinic.models import Consultation
        from apps.core.models import ApprovalStatus, Department, DepartmentType, Employee, EmployeeRole, EmploymentStatus
        from apps.doctors.models import Doctor, DoctorDepartment
        from apps.patients.models import Patient, PatientVisit
        from django.contrib.auth import get_user_model
        from rest_framework.exceptions import ValidationError

        User = get_user_model()
        doc_user = User.objects.create_user(email="doc.rls2@a.org", password="Password123!")
        doc_emp = Employee.objects.create(
            user=doc_user, hospital=self.hosp_a, employee_id="DOC-RLS2",
            designation="Physician", role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED, employment_status=EmploymentStatus.ACTIVE,
        )
        dept_clin = Department.objects.create(
            hospital=self.hosp_a, name="Clinical RLS2", department_type=DepartmentType.CLINICAL
        )
        doc_dept = DoctorDepartment.objects.create(hospital=self.hosp_a, name="Med RLS2")
        doctor = Doctor.objects.create(
            hospital=self.hosp_a, department=doc_dept, employee=doc_emp,
            doctor_code="D-RLS2", first_name="Doc", last_name="RLS",
            gender=Doctor.Gender.MALE, phone="+8801770000088",
            consultation_fee=Decimal("300.00"), status=Doctor.Status.ACTIVE,
        )
        patient = Patient.objects.create(
            hospital=self.hosp_a, patient_number="PAT-RLS2",
            first_name="P", gender="female", phone="01770000089",
        )
        visit = PatientVisit.objects.create(
            hospital=self.hosp_a, patient=patient, visit_number="VIS-RLS2",
            visit_type=PatientVisit.VisitType.OPD, visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        cons = Consultation.objects.create(
            hospital=self.hosp_a, doctor=doctor, patient_visit=visit, complaints="Check",
        )

        # Cross-hospital invoice ID fails inside protected context
        with self.assertRaises(ValidationError):
            post_consultation_to_invoice(
                consultation_id=cons.id, invoice_id=self.inv_b.id, department_id=dept_clin.id
            )

        inv = create_visit_invoice(
            hospital_id=self.hosp_a.id, patient_visit_id=visit.id, created_by_hospital_user_id=doc_emp.id
        )
        item = post_consultation_to_invoice(
            consultation_id=cons.id, invoice_id=inv.id, department_id=dept_clin.id
        )
        self.assertEqual(item.line_total, Decimal("300.00"))