from decimal import Decimal
import uuid

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.accounting.models import Account, AccountType, InvoiceStatus, Transaction
from apps.accounting.rls import accounting_rls_context
from apps.accounting.services import create_visit_invoice, post_consultation_to_invoice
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
from apps.workflow.integrations import on_consultation_completed

User = get_user_model()


class AccountingHTTPAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-ACC-API-A",
            name="Accounting API Hospital A",
            address="Dhaka",
            phone="01722000001",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-ACC-API-B",
            name="Accounting API Hospital B",
            address="Sylhet",
            phone="01722000002",
        )
        cls.clinical_dept_a = Department.objects.create(
            hospital=cls.hospital_a,
            name="Clinical A",
            department_type=DepartmentType.CLINICAL,
        )

        cls.acc_user = User.objects.create_user(email="acc.api@a.org", password="Password123!")
        cls.acc_emp = Employee.objects.create(
            user=cls.acc_user,
            hospital=cls.hospital_a,
            employee_id="ACC-API-A",
            designation="Accountant",
            role=EmployeeRole.ACCOUNTANT,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.rec_user = User.objects.create_user(email="rec.api@a.org", password="Password123!")
        cls.rec_emp = Employee.objects.create(
            user=cls.rec_user,
            hospital=cls.hospital_a,
            employee_id="REC-API-A",
            designation="Receptionist",
            role=EmployeeRole.RECEPTIONIST,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.doc_user = User.objects.create_user(email="doc.api@a.org", password="Password123!")
        cls.doc_emp = Employee.objects.create(
            user=cls.doc_user,
            hospital=cls.hospital_a,
            department=cls.clinical_dept_a,
            employee_id="DOC-API-A",
            designation="Doctor",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        cls.doc_dept = DoctorDepartment.objects.create(hospital=cls.hospital_a, name="Medicine")
        cls.doctor = Doctor.objects.create(
            hospital=cls.hospital_a,
            department=cls.doc_dept,
            employee=cls.doc_emp,
            doctor_code="D-ACC-API",
            first_name="Dr",
            last_name="API",
            consultation_fee=Decimal("500.00"),
        )
        cls.patient_a = Patient.objects.create(
            hospital=cls.hospital_a,
            patient_number="PAT-ACC-API-A",
            first_name="Api",
            last_name="Patient",
            gender="male",
            phone="01722000010",
        )

        with transaction.atomic():
            with accounting_rls_context(cls.hospital_a.id):
                cls.cash_a = Account.objects.create(
                    hospital_id=cls.hospital_a.id,
                    name="Cash A",
                    account_type=AccountType.CASH,
                    account_number="CASH-API-A",
                    opening_balance=Decimal("0.00"),
                    is_active=True,
                )
            with accounting_rls_context(cls.hospital_b.id):
                cls.cash_b = Account.objects.create(
                    hospital_id=cls.hospital_b.id,
                    name="Cash B",
                    account_type=AccountType.CASH,
                    account_number="CASH-API-B",
                    opening_balance=Decimal("0.00"),
                    is_active=True,
                )

    def setUp(self):
        self.client = APIClient()

    def _create_visit_and_draft_invoice(self, suffix="1"):
        visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number=f"VIS-ACC-API-{suffix}",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        cons = Consultation.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor,
            patient_visit=visit,
            complaints="API billing test",
        )
        on_consultation_completed(cons, actor_user=self.doc_user, actor_employee=self.doc_emp)
        inv = create_visit_invoice(
            hospital_id=self.hospital_a.id,
            patient_visit_id=visit.id,
            created_by_hospital_user_id=self.acc_emp.id,
        )
        post_consultation_to_invoice(
            consultation_id=cons.id,
            invoice_id=inv.id,
            department_id=self.clinical_dept_a.id,
        )
        return visit, inv

    def test_permissions_and_cross_hospital_isolation(self):
        _, inv = self._create_visit_and_draft_invoice("perm")

        # Unauthenticated rejected
        self.assertIn(
            self.client.get(
                "/api/accounting/invoices/",
                HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
            ).status_code,
            (401, 403),
        )

        # Unauthorized role (receptionist) rejected
        self.client.force_authenticate(user=self.rec_user)
        self.assertEqual(
            self.client.get(
                "/api/accounting/invoices/",
                HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Cross-hospital spoofing rejected for Hospital A accountant
        self.client.force_authenticate(user=self.acc_user)
        self.assertEqual(
            self.client.get(
                "/api/accounting/invoices/",
                HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(
                f"/api/accounting/invoices/{inv.id}/",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_issue_partial_full_payment_idempotency_and_invalid_account(self):
        visit, inv = self._create_visit_and_draft_invoice("flow")
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        self.client.force_authenticate(user=self.acc_user)

        # 1. Invoice list & detail & visit retrieval
        list_res = self.client.get("/api/accounting/invoices/", **headers)
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertTrue(any(row["id"] == str(inv.id) for row in list_res.data))

        detail_res = self.client.get(f"/api/accounting/invoices/{inv.id}/", **headers)
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_res.data["status"], InvoiceStatus.DRAFT)

        # 2. Issue invoice via API
        issue_res = self.client.post(f"/api/accounting/invoices/{inv.id}/issue/", **headers)
        self.assertEqual(issue_res.status_code, status.HTTP_200_OK, issue_res.data)
        self.assertEqual(issue_res.data["status"], InvoiceStatus.ISSUED)
        self.assertEqual(issue_res.data["total"], "500.00")

        # 3. Invalid account (cross-hospital or non-existent) rejected
        bad_acc_res = self.client.post(
            f"/api/accounting/invoices/{inv.id}/payments/",
            {
                "account_id": str(self.cash_b.id),
                "amount": "100.00",
                "method": "cash",
                "idempotency_key": "api-bad-acc",
            },
            format="json",
            **headers,
        )
        self.assertEqual(bad_acc_res.status_code, status.HTTP_400_BAD_REQUEST)

        bad_uuid_res = self.client.post(
            f"/api/accounting/invoices/{inv.id}/payments/",
            {
                "account_id": str(uuid.uuid4()),
                "amount": "100.00",
                "method": "cash",
                "idempotency_key": "api-missing-acc",
            },
            format="json",
            **headers,
        )
        self.assertEqual(bad_uuid_res.status_code, status.HTTP_400_BAD_REQUEST)

        # 4. Partial payment -> 201 Created, PARTIALLY_PAID, visit stays IN_PROGRESS
        p1_res = self.client.post(
            f"/api/accounting/invoices/{inv.id}/payments/",
            {
                "account_id": str(self.cash_a.id),
                "amount": "200.00",
                "method": "cash",
                "idempotency_key": "api-pay-1",
                "reference_no": "RCPT-API-1",
            },
            format="json",
            **headers,
        )
        self.assertEqual(p1_res.status_code, status.HTTP_201_CREATED, p1_res.data)
        self.assertTrue(p1_res.data["created"])
        self.assertEqual(p1_res.data["invoice"]["status"], InvoiceStatus.PARTIALLY_PAID)
        self.assertEqual(p1_res.data["invoice"]["outstanding_balance"], "300.00")

        # 5. Duplicate idempotency_key replay -> 200 OK, created=False
        p1_replay = self.client.post(
            f"/api/accounting/invoices/{inv.id}/payments/",
            {
                "account_id": str(self.cash_a.id),
                "amount": "200.00",
                "method": "cash",
                "idempotency_key": "api-pay-1",
            },
            format="json",
            **headers,
        )
        self.assertEqual(p1_replay.status_code, status.HTTP_200_OK)
        self.assertFalse(p1_replay.data["created"])
        self.assertEqual(p1_replay.data["payment"]["id"], p1_res.data["payment"]["id"])

        # Mismatched idempotency_key payload -> 400
        p1_mismatch = self.client.post(
            f"/api/accounting/invoices/{inv.id}/payments/",
            {
                "account_id": str(self.cash_a.id),
                "amount": "250.00",
                "method": "cash",
                "idempotency_key": "api-pay-1",
            },
            format="json",
            **headers,
        )
        self.assertEqual(p1_mismatch.status_code, status.HTTP_400_BAD_REQUEST)

        # Visit-level invoice & settlement check before full settlement
        visit_inv_res = self.client.get(f"/api/accounting/visits/{visit.id}/invoices/", **headers)
        self.assertEqual(visit_inv_res.status_code, status.HTTP_200_OK)
        self.assertFalse(visit_inv_res.data["billing_settled"])
        self.assertEqual(visit_inv_res.data["total_outstanding"], "300.00")

        # 6. Full remaining settlement -> PAID & PatientVisit COMPLETED
        p2_res = self.client.post(
            f"/api/accounting/invoices/{inv.id}/payments/",
            {
                "account_id": str(self.cash_a.id),
                "amount": "300.00",
                "method": "card",
                "idempotency_key": "api-pay-2",
            },
            format="json",
            **headers,
        )
        self.assertEqual(p2_res.status_code, status.HTTP_201_CREATED, p2_res.data)
        self.assertEqual(p2_res.data["invoice"]["status"], InvoiceStatus.PAID)
        self.assertEqual(p2_res.data["invoice"]["outstanding_balance"], "0.00")

        # Settlement status & payment history endpoints
        settle_res = self.client.get(f"/api/accounting/invoices/{inv.id}/settlement-status/", **headers)
        self.assertEqual(settle_res.status_code, status.HTTP_200_OK)
        self.assertTrue(settle_res.data["is_settled"])

        hist_res = self.client.get(f"/api/accounting/invoices/{inv.id}/payments/", **headers)
        self.assertEqual(hist_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(hist_res.data), 2)

        from apps.workflow.services import WorkflowOrchestrator

        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)
        WorkflowOrchestrator.checkout_visit(visit.id, actor_user=self.acc_user)
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.COMPLETED)
        with accounting_rls_context(self.hospital_a.id):
            self.assertEqual(Transaction.objects.filter(hospital_id=self.hospital_a.id).count(), 2)


class AccountingChargeHTTPAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        import datetime

        from apps.clinic.models import Prescription, PrescriptionItem
        from apps.diagnostic.models import DiagnosticTest, TestCategory, TestOrder, TestOrderItem
        from apps.pharmacy.models import (
            Manufacturer,
            Medicine,
            MedicineBatch,
            MedicineCategory,
            MedicineSale,
            MedicineSaleItem,
            Supplier,
        )

        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-CHG-A",
            name="Charge API Hospital A",
            address="Dhaka",
            phone="01733000001",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-CHG-B",
            name="Charge API Hospital B",
            address="Sylhet",
            phone="01733000002",
        )
        cls.dept_clin_a = Department.objects.create(
            hospital=cls.hospital_a, name="Clinical A", department_type=DepartmentType.CLINICAL
        )
        cls.dept_diag_a = Department.objects.create(
            hospital=cls.hospital_a, name="Diagnostic A", department_type=DepartmentType.DIAGNOSTIC
        )
        cls.dept_pharm_a = Department.objects.create(
            hospital=cls.hospital_a, name="Pharmacy A", department_type=DepartmentType.PHARMACY
        )
        cls.dept_clin_b = Department.objects.create(
            hospital=cls.hospital_b, name="Clinical B", department_type=DepartmentType.CLINICAL
        )

        cls.acc_user = User.objects.create_user(email="acc.chg@a.org", password="Password123!")
        cls.acc_emp = Employee.objects.create(
            user=cls.acc_user,
            hospital=cls.hospital_a,
            employee_id="ACC-CHG-A",
            designation="Accountant",
            role=EmployeeRole.ACCOUNTANT,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.rec_user = User.objects.create_user(email="rec.chg@a.org", password="Password123!")
        cls.rec_emp = Employee.objects.create(
            user=cls.rec_user,
            hospital=cls.hospital_a,
            employee_id="REC-CHG-A",
            designation="Receptionist",
            role=EmployeeRole.RECEPTIONIST,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.doc_user_a = User.objects.create_user(email="doc.chg@a.org", password="Password123!")
        cls.doc_emp_a = Employee.objects.create(
            user=cls.doc_user_a,
            hospital=cls.hospital_a,
            department=cls.dept_clin_a,
            employee_id="DOC-CHG-A",
            designation="Doctor",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.doc_user_b = User.objects.create_user(email="doc.chg@b.org", password="Password123!")
        cls.doc_emp_b = Employee.objects.create(
            user=cls.doc_user_b,
            hospital=cls.hospital_b,
            department=cls.dept_clin_b,
            employee_id="DOC-CHG-B",
            designation="Doctor B",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        cls.doc_dept_a = DoctorDepartment.objects.create(hospital=cls.hospital_a, name="Med A")
        cls.doctor_a = Doctor.objects.create(
            hospital=cls.hospital_a,
            department=cls.doc_dept_a,
            employee=cls.doc_emp_a,
            doctor_code="D-CHG-A",
            first_name="Doc",
            last_name="A",
            consultation_fee=Decimal("500.00"),
        )
        cls.doc_dept_b = DoctorDepartment.objects.create(hospital=cls.hospital_b, name="Med B")
        cls.doctor_b = Doctor.objects.create(
            hospital=cls.hospital_b,
            department=cls.doc_dept_b,
            employee=cls.doc_emp_b,
            doctor_code="D-CHG-B",
            first_name="Doc",
            last_name="B",
            consultation_fee=Decimal("500.00"),
        )

        cls.patient_a = Patient.objects.create(
            hospital=cls.hospital_a,
            patient_number="PAT-CHG-A",
            first_name="Pat",
            last_name="A",
            gender="male",
            phone="01733000010",
        )
        cls.patient_b = Patient.objects.create(
            hospital=cls.hospital_b,
            patient_number="PAT-CHG-B",
            first_name="Pat",
            last_name="B",
            gender="female",
            phone="01733000011",
        )

        cls.visit_a = PatientVisit.objects.create(
            hospital=cls.hospital_a,
            patient=cls.patient_a,
            visit_number="VIS-CHG-A",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        cls.visit_b = PatientVisit.objects.create(
            hospital=cls.hospital_b,
            patient=cls.patient_b,
            visit_number="VIS-CHG-B",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )

        cls.cons_a = Consultation.objects.create(
            hospital=cls.hospital_a, doctor=cls.doctor_a, patient_visit=cls.visit_a, complaints="A"
        )
        cls.cons_b = Consultation.objects.create(
            hospital=cls.hospital_b, doctor=cls.doctor_b, patient_visit=cls.visit_b, complaints="B"
        )

        # Diagnostic orders A & B
        cat_a = TestCategory.objects.create(hospital_id=cls.hospital_a.id, name="Lab A")
        test_a = DiagnosticTest.objects.create(
            hospital_id=cls.hospital_a.id,
            category=cat_a,
            test_code="T-CHG-A",
            name="CBC A",
            price=Decimal("300.00"),
            turnaround_hours=4,
        )
        cls.order_a = TestOrder.objects.create(
            hospital_id=cls.hospital_a.id,
            patient=cls.patient_a,
            patient_visit=cls.visit_a,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        TestOrderItem.objects.create(
            hospital_id=cls.hospital_a.id,
            test_order=cls.order_a,
            diagnostic_test=test_a,
            price_at_order=Decimal("300.00"),
        )
        cls.order_b = TestOrder.objects.create(
            hospital_id=cls.hospital_b.id,
            patient=cls.patient_b,
            patient_visit=cls.visit_b,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )

        # Pharmacy sales A & B
        rx_a = Prescription.objects.create(hospital=cls.hospital_a, consultation=cls.cons_a)
        mcat_a = MedicineCategory.objects.create(hospital=cls.hospital_a, name="Cat A")
        mfg_a = Manufacturer.objects.create(hospital=cls.hospital_a, name="Mfg A")
        sup_a = Supplier.objects.create(hospital=cls.hospital_a, name="Sup A", phone="01733000020")
        med_a = Medicine.objects.create(
            hospital=cls.hospital_a,
            category=mcat_a,
            manufacturer=mfg_a,
            medicine_code="M-CHG-A",
            name="Napa",
            generic_name="Paracetamol",
            medicine_type=Medicine.MedicineType.TABLET,
            strength="500mg",
            purchase_price=Decimal("5.00"),
            selling_price=Decimal("10.00"),
            reorder_level=5,
        )
        batch_a = MedicineBatch.objects.create(
            hospital=cls.hospital_a,
            medicine=med_a,
            supplier=sup_a,
            batch_number="B-CHG-A",
            expiry_date=timezone.localdate() + datetime.timedelta(days=365),
            purchase_price=Decimal("5.00"),
            selling_price=Decimal("10.00"),
            quantity_received=50,
            quantity_available=45,
        )
        rx_item_a = PrescriptionItem.objects.create(
            hospital=cls.hospital_a,
            prescription=rx_a,
            medicine_id=med_a.id,
            dosage="500mg",
            frequency="BD",
            duration_days=2,
            quantity=5,
        )
        cls.sale_a = MedicineSale.objects.create(
            hospital=cls.hospital_a,
            patient=cls.patient_a,
            prescription=rx_a,
            sale_number="SALE-CHG-A",
            sale_date=timezone.now(),
            status=MedicineSale.Status.COMPLETED,
            subtotal=Decimal("50.00"),
            discount=Decimal("0.00"),
            total_amount=Decimal("50.00"),
        )
        MedicineSaleItem.objects.create(
            hospital=cls.hospital_a,
            sale=cls.sale_a,
            batch=batch_a,
            prescription_item=rx_item_a,
            quantity=5,
            unit_price=Decimal("10.00"),
            total_price=Decimal("50.00"),
        )

        cls.sale_b = MedicineSale.objects.create(
            hospital=cls.hospital_b,
            patient=cls.patient_b,
            sale_number="SALE-CHG-B",
            sale_date=timezone.now(),
            status=MedicineSale.Status.COMPLETED,
            subtotal=Decimal("20.00"),
            discount=Decimal("0.00"),
            total_amount=Decimal("20.00"),
        )

    def setUp(self):
        self.client = APIClient()

    def test_invoice_creation_charge_posting_and_rejections(self):
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        # Unauthorized user rejected
        self.client.force_authenticate(user=self.rec_user)
        unauth_res = self.client.post(
            "/api/accounting/invoices/",
            {"patient_visit_id": str(self.visit_a.id)},
            format="json",
            **headers,
        )
        self.assertEqual(unauth_res.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.acc_user)

        # Foreign or invalid PatientVisit rejected
        self.assertEqual(
            self.client.post(
                "/api/accounting/invoices/",
                {"patient_visit_id": str(self.visit_b.id)},
                format="json",
                **headers,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.post(
                "/api/accounting/invoices/",
                {"patient_visit_id": str(uuid.uuid4())},
                format="json",
                **headers,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Successful invoice creation
        inv_res = self.client.post(
            "/api/accounting/invoices/",
            {"patient_visit_id": str(self.visit_a.id)},
            format="json",
            **headers,
        )
        self.assertEqual(inv_res.status_code, status.HTTP_201_CREATED, inv_res.data)
        inv_id = inv_res.data["id"]
        self.assertEqual(inv_res.data["status"], InvoiceStatus.DRAFT)

        # Foreign consultation and foreign department rejected
        self.assertEqual(
            self.client.post(
                f"/api/accounting/invoices/{inv_id}/charges/consultation/",
                {"consultation_id": str(self.cons_b.id), "department_id": str(self.dept_clin_a.id)},
                format="json",
                **headers,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.post(
                f"/api/accounting/invoices/{inv_id}/charges/consultation/",
                {"consultation_id": str(self.cons_a.id), "department_id": str(self.dept_clin_b.id)},
                format="json",
                **headers,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Successful consultation charge + duplicate rejection
        c_res = self.client.post(
            f"/api/accounting/invoices/{inv_id}/charges/consultation/",
            {"consultation_id": str(self.cons_a.id), "department_id": str(self.dept_clin_a.id)},
            format="json",
            **headers,
        )
        self.assertEqual(c_res.status_code, status.HTTP_201_CREATED, c_res.data)
        self.assertEqual(c_res.data["invoice"]["total"], "500.00")
        self.assertEqual(
            self.client.post(
                f"/api/accounting/invoices/{inv_id}/charges/consultation/",
                {"consultation_id": str(self.cons_a.id), "department_id": str(self.dept_clin_a.id)},
                format="json",
                **headers,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Foreign TestOrder rejected, successful diagnostic charge + duplicate rejection
        self.assertEqual(
            self.client.post(
                f"/api/accounting/invoices/{inv_id}/charges/diagnostic/",
                {"test_order_id": str(self.order_b.id), "department_id": str(self.dept_diag_a.id)},
                format="json",
                **headers,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        d_res = self.client.post(
            f"/api/accounting/invoices/{inv_id}/charges/diagnostic/",
            {"test_order_id": str(self.order_a.id), "department_id": str(self.dept_diag_a.id)},
            format="json",
            **headers,
        )
        self.assertEqual(d_res.status_code, status.HTTP_201_CREATED, d_res.data)
        self.assertEqual(d_res.data["invoice"]["total"], "800.00")
        dup_diag = self.client.post(
            f"/api/accounting/invoices/{inv_id}/charges/diagnostic/",
            {"test_order_id": str(self.order_a.id), "department_id": str(self.dept_diag_a.id)},
            format="json",
            **headers,
        )
        self.assertEqual(dup_diag.status_code, status.HTTP_200_OK)
        self.assertEqual(dup_diag.data["items"], [])
        self.assertEqual(dup_diag.data["invoice"]["total"], "800.00")

        # Foreign MedicineSale rejected, successful pharmacy charge + duplicate rejection
        self.assertEqual(
            self.client.post(
                f"/api/accounting/invoices/{inv_id}/charges/pharmacy/",
                {"medicine_sale_id": str(self.sale_b.id), "department_id": str(self.dept_pharm_a.id)},
                format="json",
                **headers,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        p_res = self.client.post(
            f"/api/accounting/invoices/{inv_id}/charges/pharmacy/",
            {"medicine_sale_id": str(self.sale_a.id), "department_id": str(self.dept_pharm_a.id)},
            format="json",
            **headers,
        )
        self.assertEqual(p_res.status_code, status.HTTP_201_CREATED, p_res.data)
        self.assertEqual(p_res.data["invoice"]["total"], "850.00")
        self.assertEqual(
            self.client.post(
                f"/api/accounting/invoices/{inv_id}/charges/pharmacy/",
                {"medicine_sale_id": str(self.sale_a.id), "department_id": str(self.dept_pharm_a.id)},
                format="json",
                **headers,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Issue invoice -> non-DRAFT invoice rejects further charges
        self.assertEqual(
            self.client.post(f"/api/accounting/invoices/{inv_id}/issue/", **headers).status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.post(
                f"/api/accounting/invoices/{inv_id}/charges/consultation/",
                {"consultation_id": str(self.cons_a.id), "department_id": str(self.dept_clin_a.id)},
                format="json",
                **headers,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )


class AccountAndCategoryManagementAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-ACC-P2-A",
            name="Accounting P2 Hospital A",
            address="Dhaka",
            phone="01722900001",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-ACC-P2-B",
            name="Accounting P2 Hospital B",
            address="Sylhet",
            phone="01722900002",
        )
        cls.dept_a = Department.objects.create(
            hospital=cls.hospital_a,
            name="OPD A",
            department_type=DepartmentType.CLINICAL,
        )
        cls.dept_b = Department.objects.create(
            hospital=cls.hospital_b,
            name="OPD B",
            department_type=DepartmentType.CLINICAL,
        )
        cls.acc_user_a = User.objects.create_user(email="acc.p2@a.org", password="Password123!")
        Employee.objects.create(
            user=cls.acc_user_a,
            hospital=cls.hospital_a,
            employee_id="ACC-P2-A",
            designation="Accountant",
            role=EmployeeRole.ACCOUNTANT,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.acc_user_b = User.objects.create_user(email="acc.p2@b.org", password="Password123!")
        Employee.objects.create(
            user=cls.acc_user_b,
            hospital=cls.hospital_b,
            employee_id="ACC-P2-B",
            designation="Accountant",
            role=EmployeeRole.ACCOUNTANT,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.doc_user_a = User.objects.create_user(email="doc.p2@a.org", password="Password123!")
        Employee.objects.create(
            user=cls.doc_user_a,
            hospital=cls.hospital_a,
            employee_id="DOC-P2-A",
            designation="Doctor",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

    def test_account_crud_activation_validation_and_isolation(self):
        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        headers_b = {"HTTP_X_HOSPITAL_ID": str(self.hospital_b.id)}

        # Unauthenticated and Doctor rejected
        self.assertIn(
            self.client.get("/api/accounting/accounts/", **headers_a).status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )
        self.client.force_authenticate(user=self.doc_user_a)
        self.assertEqual(
            self.client.post(
                "/api/accounting/accounts/",
                {"name": "Cash", "account_type": "cash", "account_number": "C-1"},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Accountant A creates account
        self.client.force_authenticate(user=self.acc_user_a)
        create_res = self.client.post(
            "/api/accounting/accounts/",
            {
                "name": "Main Cash Drawer",
                "account_type": "cash",
                "account_number": "CASH-100",
                "opening_balance": "500.00",
            },
            format="json",
            **headers_a,
        )
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED, create_res.data)
        acct_id = create_res.data["id"]

        # Duplicate account_number & negative balance rejected
        self.assertEqual(
            self.client.post(
                "/api/accounting/accounts/",
                {"name": "Dup", "account_type": "cash", "account_number": "cash-100"},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.post(
                "/api/accounting/accounts/",
                {"name": "Neg", "account_type": "cash", "account_number": "C-2", "opening_balance": "-1.00"},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Deactivate account -> hidden from default list, visible with include_inactive=true
        patch_res = self.client.patch(
            f"/api/accounting/accounts/{acct_id}/",
            {"is_active": False, "name": "Old Cash Drawer"},
            format="json",
            **headers_a,
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertFalse(patch_res.data["is_active"])
        self.assertEqual(self.client.get("/api/accounting/accounts/", **headers_a).data, [])
        all_list = self.client.get("/api/accounting/accounts/?include_inactive=true", **headers_a).data
        self.assertEqual(len(all_list), 1)
        self.assertEqual(all_list[0]["name"], "Old Cash Drawer")

        # Cross-hospital access rejected
        self.client.force_authenticate(user=self.acc_user_b)
        self.assertEqual(
            self.client.get(f"/api/accounting/accounts/{acct_id}/", **headers_b).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.patch(f"/api/accounting/accounts/{acct_id}/", {"is_active": True}, format="json", **headers_b).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_income_and_expense_category_crud_and_isolation(self):
        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        headers_b = {"HTTP_X_HOSPITAL_ID": str(self.hospital_b.id)}

        self.client.force_authenticate(user=self.acc_user_a)
        # Cross-hospital department rejected on income category
        self.assertEqual(
            self.client.post(
                "/api/accounting/income-categories/",
                {"name": "OPD", "department_id": str(self.dept_b.id)},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        inc_res = self.client.post(
            "/api/accounting/income-categories/",
            {"name": "OPD Fees", "department_id": str(self.dept_a.id)},
            format="json",
            **headers_a,
        )
        self.assertEqual(inc_res.status_code, status.HTTP_201_CREATED, inc_res.data)
        inc_id = inc_res.data["id"]

        # Duplicate income category name rejected
        self.assertEqual(
            self.client.post(
                "/api/accounting/income-categories/",
                {"name": "opd fees"},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/accounting/income-categories/{inc_id}/",
                {"name": "Consultation Income"},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_200_OK,
        )

        # Expense category create, duplicate, update
        exp_res = self.client.post(
            "/api/accounting/expense-categories/",
            {"name": "Utilities"},
            format="json",
            **headers_a,
        )
        self.assertEqual(exp_res.status_code, status.HTTP_201_CREATED, exp_res.data)
        exp_id = exp_res.data["id"]
        self.assertEqual(
            self.client.post(
                "/api/accounting/expense-categories/",
                {"name": "utilities"},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/accounting/expense-categories/{exp_id}/",
                {"name": "Hospital Utilities"},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_200_OK,
        )

        # Cross-hospital isolation
        self.client.force_authenticate(user=self.acc_user_b)
        self.assertEqual(self.client.get("/api/accounting/income-categories/", **headers_b).data, [])
        self.assertEqual(self.client.get("/api/accounting/expense-categories/", **headers_b).data, [])
        self.assertEqual(
            self.client.patch(f"/api/accounting/income-categories/{inc_id}/", {"name": "Hack"}, format="json", **headers_b).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.patch(f"/api/accounting/expense-categories/{exp_id}/", {"name": "Hack"}, format="json", **headers_b).status_code,
            status.HTTP_404_NOT_FOUND,
        )


class ExpenseManagementAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-ACC-EXP-A",
            name="Accounting Exp Hospital A",
            address="Dhaka",
            phone="01723900001",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-ACC-EXP-B",
            name="Accounting Exp Hospital B",
            address="Sylhet",
            phone="01723900002",
        )
        cls.acc_user_a = User.objects.create_user(email="acc.exp@a.org", password="Password123!")
        Employee.objects.create(
            user=cls.acc_user_a,
            hospital=cls.hospital_a,
            employee_id="ACC-EXP-A",
            designation="Accountant",
            role=EmployeeRole.ACCOUNTANT,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.acc_user_b = User.objects.create_user(email="acc.exp@b.org", password="Password123!")
        Employee.objects.create(
            user=cls.acc_user_b,
            hospital=cls.hospital_b,
            employee_id="ACC-EXP-B",
            designation="Accountant",
            role=EmployeeRole.ACCOUNTANT,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.doc_user_a = User.objects.create_user(email="doc.exp@a.org", password="Password123!")
        Employee.objects.create(
            user=cls.doc_user_a,
            hospital=cls.hospital_a,
            employee_id="DOC-EXP-A",
            designation="Doctor",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        with transaction.atomic():
            with accounting_rls_context(cls.hospital_a.id):
                from apps.accounting.models import ExpenseCategory

                cls.cat_a = ExpenseCategory.objects.create(hospital_id=cls.hospital_a.id, name="Lab Supplies")
                cls.acct_a = Account.objects.create(
                    hospital_id=cls.hospital_a.id,
                    name="Cash A",
                    account_type=AccountType.CASH,
                    account_number="EXP-CASH-A",
                    opening_balance=Decimal("1000.00"),
                    is_active=True,
                )
                cls.inactive_acct_a = Account.objects.create(
                    hospital_id=cls.hospital_a.id,
                    name="Closed Cash A",
                    account_type=AccountType.CASH,
                    account_number="EXP-CASH-A-OLD",
                    opening_balance=Decimal("0.00"),
                    is_active=False,
                )
            with accounting_rls_context(cls.hospital_b.id):
                from apps.accounting.models import ExpenseCategory

                cls.cat_b = ExpenseCategory.objects.create(hospital_id=cls.hospital_b.id, name="Lab Supplies B")
                cls.acct_b = Account.objects.create(
                    hospital_id=cls.hospital_b.id,
                    name="Cash B",
                    account_type=AccountType.CASH,
                    account_number="EXP-CASH-B",
                    opening_balance=Decimal("1000.00"),
                    is_active=True,
                )

    def test_expense_lifecycle_validation_ledger_and_isolation(self):
        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        headers_b = {"HTTP_X_HOSPITAL_ID": str(self.hospital_b.id)}

        # Unauthorized doctor rejected
        self.client.force_authenticate(user=self.doc_user_a)
        self.assertEqual(self.client.get("/api/accounting/expenses/", **headers_a).status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.acc_user_a)
        # Invalid amount, cross-hospital category, cross-hospital/inactive account rejected
        for bad_payload in [
            {"expense_category_id": str(self.cat_a.id), "account_id": str(self.acct_a.id), "amount": "0.00", "expense_date": "2026-12-14", "description": "Zero"},
            {"expense_category_id": str(self.cat_b.id), "account_id": str(self.acct_a.id), "amount": "50.00", "expense_date": "2026-12-14", "description": "Cross cat"},
            {"expense_category_id": str(self.cat_a.id), "account_id": str(self.acct_b.id), "amount": "50.00", "expense_date": "2026-12-14", "description": "Cross acct"},
            {"expense_category_id": str(self.cat_a.id), "account_id": str(self.inactive_acct_a.id), "amount": "50.00", "expense_date": "2026-12-14", "description": "Inactive acct"},
        ]:
            self.assertEqual(
                self.client.post("/api/accounting/expenses/", bad_payload, format="json", **headers_a).status_code,
                status.HTTP_400_BAD_REQUEST,
            )

        # Create draft expense
        create_res = self.client.post(
            "/api/accounting/expenses/",
            {
                "expense_category_id": str(self.cat_a.id),
                "account_id": str(self.acct_a.id),
                "amount": "250.00",
                "expense_date": "2026-12-14",
                "description": "Reagent kit",
            },
            format="json",
            **headers_a,
        )
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED, create_res.data)
        exp_id = create_res.data["id"]
        self.assertEqual(create_res.data["status"], "draft")
        self.assertFalse(create_res.data["has_ledger_transaction"])

        # Update draft expense
        patch_res = self.client.patch(
            f"/api/accounting/expenses/{exp_id}/",
            {"amount": "300.00", "description": "Reagent kit v2"},
            format="json",
            **headers_a,
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.data["amount"], "300.00")

        # Invalid jump draft -> paid rejected
        self.assertEqual(
            self.client.post(
                f"/api/accounting/expenses/{exp_id}/transition-status/",
                {"status": "paid"},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Valid lifecycle: draft -> pending_approval -> approved -> paid
        self.assertEqual(
            self.client.post(f"/api/accounting/expenses/{exp_id}/transition-status/", {"status": "pending_approval"}, format="json", **headers_a).status_code,
            status.HTTP_200_OK,
        )
        app_res = self.client.post(
            f"/api/accounting/expenses/{exp_id}/transition-status/",
            {"status": "approved"},
            format="json",
            **headers_a,
        )
        self.assertEqual(app_res.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(app_res.data["approved_by_hospital_user_id"])

        paid_res = self.client.post(
            f"/api/accounting/expenses/{exp_id}/transition-status/",
            {"status": "paid"},
            format="json",
            **headers_a,
        )
        self.assertEqual(paid_res.status_code, status.HTTP_200_OK, paid_res.data)
        self.assertEqual(paid_res.data["status"], "paid")
        self.assertTrue(paid_res.data["has_ledger_transaction"])

        # Paid expense cannot be edited or transitioned again, and created exactly 1 EXPENSE Transaction
        self.assertEqual(
            self.client.patch(f"/api/accounting/expenses/{exp_id}/", {"amount": "999.00"}, format="json", **headers_a).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.post(f"/api/accounting/expenses/{exp_id}/transition-status/", {"status": "paid"}, format="json", **headers_a).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        with accounting_rls_context(self.hospital_a.id):
            txs = Transaction.objects.filter(hospital_id=self.hospital_a.id, expense_id=exp_id)
            self.assertEqual(txs.count(), 1)
            self.assertEqual(txs.first().transaction_type, "expense")
            self.assertEqual(txs.first().amount, Decimal("300.00"))

        # Cross-hospital isolation
        self.client.force_authenticate(user=self.acc_user_b)
        self.assertEqual(self.client.get("/api/accounting/expenses/", **headers_b).data, [])
        self.assertEqual(self.client.get(f"/api/accounting/expenses/{exp_id}/", **headers_b).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            self.client.post(f"/api/accounting/expenses/{exp_id}/transition-status/", {"status": "rejected"}, format="json", **headers_b).status_code,
            status.HTTP_404_NOT_FOUND,
        )


class TransactionLedgerReadOnlyAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-ACC-TX-A",
            name="Accounting TX Hospital A",
            address="Dhaka",
            phone="01724900001",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-ACC-TX-B",
            name="Accounting TX Hospital B",
            address="Sylhet",
            phone="01724900002",
        )
        cls.acc_user_a = User.objects.create_user(email="acc.tx@a.org", password="Password123!")
        Employee.objects.create(
            user=cls.acc_user_a,
            hospital=cls.hospital_a,
            employee_id="ACC-TX-A",
            designation="Accountant",
            role=EmployeeRole.ACCOUNTANT,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.admin_user_a = User.objects.create_user(email="admin.tx@a.org", password="Password123!")
        Employee.objects.create(
            user=cls.admin_user_a,
            hospital=cls.hospital_a,
            employee_id="ADM-TX-A",
            designation="Hospital Admin",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.doc_user_a = User.objects.create_user(email="doc.tx@a.org", password="Password123!")
        Employee.objects.create(
            user=cls.doc_user_a,
            hospital=cls.hospital_a,
            employee_id="DOC-TX-A",
            designation="Doctor",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.acc_user_b = User.objects.create_user(email="acc.tx@b.org", password="Password123!")
        Employee.objects.create(
            user=cls.acc_user_b,
            hospital=cls.hospital_b,
            employee_id="ACC-TX-B",
            designation="Accountant",
            role=EmployeeRole.ACCOUNTANT,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.superuser = User.objects.create_superuser(email="super.tx@hms.org", password="Password123!")

        from datetime import date
        from apps.accounting.models import Expense, ExpenseCategory, ExpenseStatus, TransactionType

        with transaction.atomic():
            with accounting_rls_context(cls.hospital_a.id):
                cls.acct_a1 = Account.objects.create(
                    hospital_id=cls.hospital_a.id,
                    name="Cash Drawer A1",
                    account_type=AccountType.CASH,
                    account_number="TX-CASH-A1",
                    opening_balance=Decimal("0.00"),
                    is_active=True,
                )
                cls.acct_a2 = Account.objects.create(
                    hospital_id=cls.hospital_a.id,
                    name="Bank Account A2",
                    account_type=AccountType.BANK,
                    account_number="TX-BANK-A2",
                    opening_balance=Decimal("0.00"),
                    is_active=True,
                )
                cls.exp_cat_a = ExpenseCategory.objects.create(hospital_id=cls.hospital_a.id, name="Supplies")
                cls.exp_a1 = Expense.objects.create(
                    hospital_id=cls.hospital_a.id,
                    expense_category=cls.exp_cat_a,
                    account=cls.acct_a1,
                    amount=Decimal("100.00"),
                    expense_date=date(2026, 12, 10),
                    description="Gloves purchase",
                    status=ExpenseStatus.PAID,
                )
                cls.tx_a1 = Transaction.objects.create(
                    hospital_id=cls.hospital_a.id,
                    account=cls.acct_a1,
                    expense_category=cls.exp_cat_a,
                    expense=cls.exp_a1,
                    transaction_type=TransactionType.EXPENSE,
                    amount=Decimal("100.00"),
                    transaction_date=date(2026, 12, 10),
                    description="Gloves purchase",
                )
                cls.exp_a2 = Expense.objects.create(
                    hospital_id=cls.hospital_a.id,
                    expense_category=cls.exp_cat_a,
                    account=cls.acct_a2,
                    amount=Decimal("250.00"),
                    expense_date=date(2026, 12, 12),
                    description="Lab reagent",
                    status=ExpenseStatus.PAID,
                )
                cls.tx_a2 = Transaction.objects.create(
                    hospital_id=cls.hospital_a.id,
                    account=cls.acct_a2,
                    expense_category=cls.exp_cat_a,
                    expense=cls.exp_a2,
                    transaction_type=TransactionType.EXPENSE,
                    amount=Decimal("250.00"),
                    transaction_date=date(2026, 12, 12),
                    description="Lab reagent",
                )

            with accounting_rls_context(cls.hospital_b.id):
                cls.acct_b = Account.objects.create(
                    hospital_id=cls.hospital_b.id,
                    name="Cash B",
                    account_type=AccountType.CASH,
                    account_number="TX-CASH-B",
                    opening_balance=Decimal("0.00"),
                    is_active=True,
                )
                cls.exp_cat_b = ExpenseCategory.objects.create(hospital_id=cls.hospital_b.id, name="Supplies B")
                cls.exp_b = Expense.objects.create(
                    hospital_id=cls.hospital_b.id,
                    expense_category=cls.exp_cat_b,
                    account=cls.acct_b,
                    amount=Decimal("50.00"),
                    expense_date=date(2026, 12, 11),
                    description="Other hospital expense",
                    status=ExpenseStatus.PAID,
                )
                cls.tx_b = Transaction.objects.create(
                    hospital_id=cls.hospital_b.id,
                    account=cls.acct_b,
                    expense_category=cls.exp_cat_b,
                    expense=cls.exp_b,
                    transaction_type=TransactionType.EXPENSE,
                    amount=Decimal("50.00"),
                    transaction_date=date(2026, 12, 11),
                    description="Other hospital expense",
                )

    def test_ledger_permissions_isolation_filters_pagination_and_immutability(self):
        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        headers_b = {"HTTP_X_HOSPITAL_ID": str(self.hospital_b.id)}

        # Unauthenticated & Doctor rejected
        self.assertIn(
            self.client.get("/api/accounting/transactions/", **headers_a).status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )
        self.client.force_authenticate(user=self.doc_user_a)
        self.assertEqual(self.client.get("/api/accounting/transactions/", **headers_a).status_code, status.HTTP_403_FORBIDDEN)

        # Hospital Admin & Superuser allowed
        for user in (self.admin_user_a, self.superuser, self.acc_user_a):
            self.client.force_authenticate(user=user)
            res = self.client.get("/api/accounting/transactions/", **headers_a)
            self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
            self.assertEqual(res.data["count"], 2)

        # Detail retrieval & cross-hospital isolation
        detail_res = self.client.get(f"/api/accounting/transactions/{self.tx_a1.id}/", **headers_a)
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_res.data["account_name"], "Cash Drawer A1")

        self.client.force_authenticate(user=self.acc_user_b)
        b_list = self.client.get("/api/accounting/transactions/", **headers_b)
        self.assertEqual(b_list.data["count"], 1)
        self.assertEqual(b_list.data["results"][0]["id"], str(self.tx_b.id))
        self.assertEqual(
            self.client.get(f"/api/accounting/transactions/{self.tx_a1.id}/", **headers_b).status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # Filters, search & pagination for Accountant A
        self.client.force_authenticate(user=self.acc_user_a)
        by_acct = self.client.get(f"/api/accounting/transactions/?account_id={self.acct_a2.id}", **headers_a)
        self.assertEqual(by_acct.data["count"], 1)
        self.assertEqual(by_acct.data["results"][0]["id"], str(self.tx_a2.id))

        by_date = self.client.get("/api/accounting/transactions/?date_from=2026-12-11&date_to=2026-12-12", **headers_a)
        self.assertEqual(by_date.data["count"], 1)

        by_search = self.client.get("/api/accounting/transactions/?search=Gloves", **headers_a)
        self.assertEqual(by_search.data["count"], 1)
        self.assertEqual(by_search.data["results"][0]["id"], str(self.tx_a1.id))

        paged = self.client.get("/api/accounting/transactions/?page=2&page_size=1", **headers_a)
        self.assertEqual(paged.status_code, status.HTTP_200_OK)
        self.assertEqual(paged.data["count"], 2)
        self.assertEqual(len(paged.data["results"]), 1)

        # Invalid filter params rejected
        for bad_qs in [
            "transaction_type=invalid",
            "account_id=not-a-uuid",
            "date_from=bad-date",
            "date_from=2026-12-15&date_to=2026-12-10",
            "page=0",
            "page_size=500",
        ]:
            self.assertEqual(
                self.client.get(f"/api/accounting/transactions/?{bad_qs}", **headers_a).status_code,
                status.HTTP_400_BAD_REQUEST,
            )

        # Strictly read-only: write/update/delete HTTP methods rejected (405)
        self.assertEqual(
            self.client.post("/api/accounting/transactions/", {}, format="json", **headers_a).status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )
        self.assertEqual(
            self.client.patch(f"/api/accounting/transactions/{self.tx_a1.id}/", {"description": "Edit"}, format="json", **headers_a).status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )
        self.assertEqual(
            self.client.delete(f"/api/accounting/transactions/{self.tx_a1.id}/", **headers_a).status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )


class FinancialReportsAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        from datetime import date, datetime, timezone as dt_timezone
        from apps.accounting.models import (
            Expense,
            ExpenseCategory,
            ExpenseStatus,
            IncomeCategory,
            Invoice,
            InvoiceStatus,
            Payment,
            PaymentKind,
            PaymentMethod,
            PaymentStatus,
            TransactionType,
        )

        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-ACC-REP-A",
            name="Accounting Rep Hospital A",
            address="Dhaka",
            phone="01725900001",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-ACC-REP-B",
            name="Accounting Rep Hospital B",
            address="Sylhet",
            phone="01725900002",
        )
        cls.acc_user_a = User.objects.create_user(email="acc.rep@a.org", password="Password123!")
        Employee.objects.create(
            user=cls.acc_user_a,
            hospital=cls.hospital_a,
            employee_id="ACC-REP-A",
            designation="Accountant",
            role=EmployeeRole.ACCOUNTANT,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.admin_user_a = User.objects.create_user(email="admin.rep@a.org", password="Password123!")
        Employee.objects.create(
            user=cls.admin_user_a,
            hospital=cls.hospital_a,
            employee_id="ADM-REP-A",
            designation="Hospital Admin",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.doc_user_a = User.objects.create_user(email="doc.rep@a.org", password="Password123!")
        Employee.objects.create(
            user=cls.doc_user_a,
            hospital=cls.hospital_a,
            employee_id="DOC-REP-A",
            designation="Doctor",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.acc_user_b = User.objects.create_user(email="acc.rep@b.org", password="Password123!")
        Employee.objects.create(
            user=cls.acc_user_b,
            hospital=cls.hospital_b,
            employee_id="ACC-REP-B",
            designation="Accountant",
            role=EmployeeRole.ACCOUNTANT,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.superuser = User.objects.create_superuser(email="super.rep@hms.org", password="Password123!")

        with transaction.atomic():
            with accounting_rls_context(cls.hospital_a.id):
                cls.acct_a = Account.objects.create(
                    hospital_id=cls.hospital_a.id,
                    name="Cash A",
                    account_type=AccountType.CASH,
                    account_number="REP-CASH-A",
                    opening_balance=Decimal("1000.00"),
                    is_active=True,
                )
                cls.inc_cat_a = IncomeCategory.objects.create(hospital_id=cls.hospital_a.id, name="OPD")
                cls.exp_cat_a = ExpenseCategory.objects.create(hospital_id=cls.hospital_a.id, name="Reagents")

                # Invoices: 1 draft (100), 1 partially paid (200 total, 75.50 paid), 1 voided (500)
                cls.inv_draft = Invoice.objects.create(
                    hospital_id=cls.hospital_a.id,
                    created_by_hospital_user_id=cls.acc_user_a.id,
                    invoice_number="INV-REP-D",
                    subtotal=Decimal("100.00"),
                    discount=Decimal("0.00"),
                    total=Decimal("100.00"),
                    amount_paid=Decimal("0.00"),
                    status=InvoiceStatus.DRAFT,
                    issued_at=datetime(2026, 12, 5, tzinfo=dt_timezone.utc),
                )
                cls.inv_partial = Invoice.objects.create(
                    hospital_id=cls.hospital_a.id,
                    created_by_hospital_user_id=cls.acc_user_a.id,
                    invoice_number="INV-REP-P",
                    subtotal=Decimal("200.00"),
                    discount=Decimal("0.00"),
                    total=Decimal("200.00"),
                    amount_paid=Decimal("75.50"),
                    status=InvoiceStatus.PARTIALLY_PAID,
                    issued_at=datetime(2026, 12, 10, tzinfo=dt_timezone.utc),
                )
                Invoice.objects.create(
                    hospital_id=cls.hospital_a.id,
                    created_by_hospital_user_id=cls.acc_user_a.id,
                    invoice_number="INV-REP-V",
                    subtotal=Decimal("500.00"),
                    discount=Decimal("0.00"),
                    total=Decimal("500.00"),
                    amount_paid=Decimal("0.00"),
                    status=InvoiceStatus.VOIDED,
                    issued_at=datetime(2026, 12, 10, tzinfo=dt_timezone.utc),
                )

                pmt = Payment.objects.create(
                    hospital_id=cls.hospital_a.id,
                    invoice=cls.inv_partial,
                    account=cls.acct_a,
                    received_by_hospital_user_id=cls.acc_user_a.id,
                    amount=Decimal("75.50"),
                    method=PaymentMethod.CASH,
                    kind=PaymentKind.PAYMENT,
                    status=PaymentStatus.COMPLETED,
                    reference_no="R-1",
                    idempotency_key="rep-pmt-1",
                    paid_at=datetime(2026, 12, 10, tzinfo=dt_timezone.utc),
                )
                Transaction.objects.create(
                    hospital_id=cls.hospital_a.id,
                    account=cls.acct_a,
                    income_category=cls.inc_cat_a,
                    payment=pmt,
                    transaction_type=TransactionType.INCOME,
                    amount=Decimal("75.50"),
                    transaction_date=date(2026, 12, 10),
                    description="Partial payment",
                )
                # Refund payment + REFUND transaction (must be excluded from net)
                pmt_ref = Payment.objects.create(
                    hospital_id=cls.hospital_a.id,
                    invoice=cls.inv_partial,
                    account=cls.acct_a,
                    received_by_hospital_user_id=cls.acc_user_a.id,
                    refunded_payment=pmt,
                    amount=Decimal("10.00"),
                    method=PaymentMethod.CASH,
                    kind=PaymentKind.REFUND,
                    status=PaymentStatus.COMPLETED,
                    reference_no="REF-1",
                    idempotency_key="rep-pmt-ref-1",
                    paid_at=datetime(2026, 12, 11, tzinfo=dt_timezone.utc),
                )
                Transaction.objects.create(
                    hospital_id=cls.hospital_a.id,
                    account=cls.acct_a,
                    payment=pmt_ref,
                    transaction_type=TransactionType.REFUND,
                    amount=Decimal("10.00"),
                    transaction_date=date(2026, 12, 11),
                    description="Excluded refund",
                )

                # Paid expense (25.25) + draft expense (999.00, must not count as paid)
                exp_paid = Expense.objects.create(
                    hospital_id=cls.hospital_a.id,
                    expense_category=cls.exp_cat_a,
                    account=cls.acct_a,
                    amount=Decimal("25.25"),
                    expense_date=date(2026, 12, 12),
                    description="Paid reagent",
                    status=ExpenseStatus.PAID,
                )
                Transaction.objects.create(
                    hospital_id=cls.hospital_a.id,
                    account=cls.acct_a,
                    expense_category=cls.exp_cat_a,
                    expense=exp_paid,
                    transaction_type=TransactionType.EXPENSE,
                    amount=Decimal("25.25"),
                    transaction_date=date(2026, 12, 12),
                    description="Paid reagent",
                )
                Expense.objects.create(
                    hospital_id=cls.hospital_a.id,
                    expense_category=cls.exp_cat_a,
                    account=cls.acct_a,
                    amount=Decimal("999.00"),
                    expense_date=date(2026, 12, 12),
                    description="Unpaid draft",
                    status=ExpenseStatus.DRAFT,
                )

    def test_reports_permissions_calculations_filters_and_isolation(self):
        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        headers_b = {"HTTP_X_HOSPITAL_ID": str(self.hospital_b.id)}

        # Unauthenticated & Doctor rejected
        self.assertIn(
            self.client.get("/api/accounting/reports/overview/", **headers_a).status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )
        self.client.force_authenticate(user=self.doc_user_a)
        self.assertEqual(self.client.get("/api/accounting/reports/overview/", **headers_a).status_code, status.HTTP_403_FORBIDDEN)

        # Superuser, Hospital Admin, Accountant allowed
        for user in (self.superuser, self.admin_user_a, self.acc_user_a):
            self.client.force_authenticate(user=user)
            ov = self.client.get("/api/accounting/reports/overview/", **headers_a)
            self.assertEqual(ov.status_code, status.HTTP_200_OK, ov.data)

        # Overview calculations (Decimal precision, refunds subtracted from net, draft/voided excluded from billed/outstanding)
        ov_data = self.client.get("/api/accounting/reports/overview/", **headers_a).data
        self.assertEqual(ov_data["gross_income"], "75.50")
        self.assertEqual(ov_data["total_refunds"], "10.00")
        self.assertEqual(ov_data["net_income"], "65.50")
        self.assertEqual(ov_data["total_income"], "65.50")
        self.assertEqual(ov_data["total_expenses"], "25.25")
        self.assertEqual(ov_data["net_difference"], "40.25")
        self.assertFalse(ov_data["refunds_and_reversals_excluded_from_net"])
        self.assertTrue(ov_data["reversals_excluded_from_net"])
        self.assertEqual(ov_data["billed_total"], "200.00")
        self.assertEqual(ov_data["outstanding_invoice_balance"], "124.50")

        # Income & Expense reports with category filter
        inc_res = self.client.get(f"/api/accounting/reports/income/?category_id={self.inc_cat_a.id}", **headers_a)
        self.assertEqual(inc_res.data["gross_income"], "75.50")
        exp_res = self.client.get(f"/api/accounting/reports/expenses/?category_id={self.exp_cat_a.id}", **headers_a)
        self.assertEqual(exp_res.data["total_paid_expenses"], "25.25")

        # Account summary (opening_balance 1000.00 + (75.50 - 10.00) - 25.25 = 1040.25)
        acct_res = self.client.get("/api/accounting/reports/accounts/", **headers_a)
        self.assertFalse(acct_res.data["opening_balance_in_ledger"])
        self.assertEqual(acct_res.data["accounts"][0]["refund_total"], "10.00")
        self.assertEqual(acct_res.data["accounts"][0]["net_income_total"], "65.50")
        self.assertEqual(acct_res.data["accounts"][0]["derived_balance"], "1040.25")

        # Periodic daily/monthly/yearly + invalid ranges
        for period in ("daily", "monthly", "yearly"):
            p_res = self.client.get(f"/api/accounting/reports/periodic/?period={period}", **headers_a)
            self.assertEqual(p_res.status_code, status.HTTP_200_OK)
            self.assertTrue(len(p_res.data["series"]) >= 1)
        self.assertEqual(
            self.client.get("/api/accounting/reports/periodic/?period=weekly", **headers_a).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.get("/api/accounting/reports/overview/?date_from=2026-12-20&date_to=2026-12-10", **headers_a).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.get("/api/accounting/reports/periodic/?period=daily&date_from=2025-01-01&date_to=2026-12-31", **headers_a).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Hospital B empty dataset isolation
        self.client.force_authenticate(user=self.acc_user_b)
        ov_b = self.client.get("/api/accounting/reports/overview/", **headers_b).data
        self.assertEqual(ov_b["total_income"], "0.00")
        self.assertEqual(ov_b["total_expenses"], "0.00")
        self.assertEqual(ov_b["total_invoices"], 0)


class RefundAndInvoiceVoidAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        from datetime import datetime, timezone as dt_timezone
        from apps.patients.models import Patient, PatientVisit

        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-ACC-P6-A",
            name="Accounting P6 Hospital A",
            address="Dhaka",
            phone="01726900001",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-ACC-P6-B",
            name="Accounting P6 Hospital B",
            address="Sylhet",
            phone="01726900002",
        )
        cls.dept_a = Department.objects.create(
            hospital=cls.hospital_a,
            name="Clinical P6",
            department_type=DepartmentType.CLINICAL,
        )
        cls.acc_user_a = User.objects.create_user(email="acc.p6@a.org", password="Password123!")
        Employee.objects.create(
            user=cls.acc_user_a,
            hospital=cls.hospital_a,
            employee_id="ACC-P6-A",
            designation="Accountant",
            role=EmployeeRole.ACCOUNTANT,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.doc_user_a = User.objects.create_user(email="doc.p6@a.org", password="Password123!")
        Employee.objects.create(
            user=cls.doc_user_a,
            hospital=cls.hospital_a,
            employee_id="DOC-P6-A",
            designation="Doctor",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.acc_user_b = User.objects.create_user(email="acc.p6@b.org", password="Password123!")
        Employee.objects.create(
            user=cls.acc_user_b,
            hospital=cls.hospital_b,
            employee_id="ACC-P6-B",
            designation="Accountant",
            role=EmployeeRole.ACCOUNTANT,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        cls.patient_a = Patient.objects.create(
            hospital=cls.hospital_a,
            patient_number="P6-PAT-001",
            first_name="Tariq",
            last_name="Hasan",
            phone="01726000011",
            gender="male",
        )
        cls.completed_visit_a = PatientVisit.objects.create(
            hospital=cls.hospital_a,
            patient=cls.patient_a,
            visit_number="VIS-P6-COMP",
            visit_date=datetime(2026, 12, 10, tzinfo=dt_timezone.utc),
            status=PatientVisit.Status.COMPLETED,
        )

        with transaction.atomic():
            with accounting_rls_context(cls.hospital_a.id):
                cls.acct_a = Account.objects.create(
                    hospital_id=cls.hospital_a.id,
                    name="Cash P6",
                    account_type=AccountType.CASH,
                    account_number="P6-CASH-A",
                    opening_balance=Decimal("0.00"),
                    is_active=True,
                )

    def test_partial_and_full_refund_idempotency_rollback_and_visit_preservation(self):
        from unittest.mock import patch
        from apps.accounting.models import Invoice, InvoiceItem, InvoiceItemStatus, Payment, PaymentKind, PaymentStatus, TransactionType

        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        headers_b = {"HTTP_X_HOSPITAL_ID": str(self.hospital_b.id)}

        # Create issued invoice for completed visit and pay in full (200.00)
        with transaction.atomic():
            with accounting_rls_context(self.hospital_a.id):
                inv = Invoice.objects.create(
                    hospital_id=self.hospital_a.id,
                    patient_id=self.patient_a.id,
                    patient_visit_id=self.completed_visit_a.id,
                    created_by_hospital_user_id=self.acc_user_a.id,
                    invoice_number="INV-P6-REF-1",
                    subtotal=Decimal("200.00"),
                    discount=Decimal("0.00"),
                    total=Decimal("200.00"),
                    amount_paid=Decimal("0.00"),
                    status=InvoiceStatus.ISSUED,
                    issued_at=timezone.now(),
                )
                InvoiceItem.objects.create(
                    hospital_id=self.hospital_a.id,
                    invoice=inv,
                    department_id=self.dept_a.id,
                    description="Consultation",
                    quantity=1,
                    unit_price=Decimal("200.00"),
                    line_total=Decimal("200.00"),
                    status=InvoiceItemStatus.ACTIVE,
                )

        self.client.force_authenticate(user=self.acc_user_a)
        pay_res = self.client.post(
            f"/api/accounting/invoices/{inv.id}/payments/",
            {
                "account_id": str(self.acct_a.id),
                "amount": "200.00",
                "method": "cash",
                "idempotency_key": "p6-pay-1",
            },
            format="json",
            **headers_a,
        )
        self.assertEqual(pay_res.status_code, status.HTTP_201_CREATED, pay_res.data)
        orig_payment_id = pay_res.data["payment"]["id"]

        # Unauthorized role & cross-hospital rejected
        self.client.force_authenticate(user=self.doc_user_a)
        self.assertEqual(
            self.client.post(
                f"/api/accounting/payments/{orig_payment_id}/refund/",
                {"amount": "50.00", "idempotency_key": "p6-ref-unauth"},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.client.force_authenticate(user=self.acc_user_b)
        self.assertEqual(
            self.client.post(
                f"/api/accounting/payments/{orig_payment_id}/refund/",
                {"amount": "50.00", "idempotency_key": "p6-ref-cross"},
                format="json",
                **headers_b,
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # Rollback if Transaction creation fails -> no refund Payment created
        self.client.force_authenticate(user=self.acc_user_a)
        with patch("apps.accounting.services.Transaction.objects.create", side_effect=RuntimeError("Simulated failure")):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    f"/api/accounting/payments/{orig_payment_id}/refund/",
                    {"amount": "50.00", "idempotency_key": "p6-ref-rollback"},
                    format="json",
                    **headers_a,
                )
        with accounting_rls_context(self.hospital_a.id):
            self.assertEqual(Payment.objects.filter(hospital_id=self.hospital_a.id, kind=PaymentKind.REFUND).count(), 0)

        # Partial refund #1 (50.00) -> invoice becomes PARTIALLY_PAID (amount_paid=150.00)
        ref1 = self.client.post(
            f"/api/accounting/payments/{orig_payment_id}/refund/",
            {"amount": "50.00", "idempotency_key": "p6-ref-1", "reference_no": "REF-A1"},
            format="json",
            **headers_a,
        )
        self.assertEqual(ref1.status_code, status.HTTP_201_CREATED, ref1.data)
        self.assertTrue(ref1.data["created"])
        self.assertEqual(ref1.data["refund"]["account_id"], str(self.acct_a.id))
        self.assertEqual(ref1.data["invoice"]["amount_paid"], "150.00")
        self.assertEqual(ref1.data["invoice"]["status"], InvoiceStatus.PARTIALLY_PAID)

        # Duplicate idempotency key returns existing (200) without duplicate ledger entry
        dup_ref = self.client.post(
            f"/api/accounting/payments/{orig_payment_id}/refund/",
            {"amount": "50.00", "idempotency_key": "p6-ref-1"},
            format="json",
            **headers_a,
        )
        self.assertEqual(dup_ref.status_code, status.HTTP_200_OK)
        self.assertFalse(dup_ref.data["created"])

        # Over-refund rejected (150.01 > 150.00 remaining)
        self.assertEqual(
            self.client.post(
                f"/api/accounting/payments/{orig_payment_id}/refund/",
                {"amount": "150.01", "idempotency_key": "p6-ref-over"},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Partial refund #2 (150.00) -> invoice becomes ISSUED (amount_paid=0.00), completed visit stays COMPLETED
        ref2 = self.client.post(
            f"/api/accounting/payments/{orig_payment_id}/refund/",
            {"amount": "150.00", "idempotency_key": "p6-ref-2"},
            format="json",
            **headers_a,
        )
        self.assertEqual(ref2.status_code, status.HTTP_201_CREATED, ref2.data)
        self.assertEqual(ref2.data["invoice"]["amount_paid"], "0.00")
        self.assertEqual(ref2.data["invoice"]["status"], InvoiceStatus.ISSUED)

        self.completed_visit_a.refresh_from_db()
        self.assertEqual(self.completed_visit_a.status, self.completed_visit_a.Status.COMPLETED)

        # Cannot refund a refund record
        refund_id = ref1.data["refund"]["id"]
        self.assertEqual(
            self.client.post(
                f"/api/accounting/payments/{refund_id}/refund/",
                {"amount": "10.00", "idempotency_key": "p6-ref-of-ref"},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Refund list endpoint & original payment preserved
        list_res = self.client.get(f"/api/accounting/payments/{orig_payment_id}/refunds/", **headers_a)
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_res.data), 2)
        with accounting_rls_context(self.hospital_a.id):
            orig = Payment.objects.get(id=orig_payment_id, hospital_id=self.hospital_a.id)
            self.assertEqual(orig.amount, Decimal("200.00"))
            self.assertEqual(orig.status, PaymentStatus.COMPLETED)
            self.assertEqual(
                Transaction.objects.filter(hospital_id=self.hospital_a.id, transaction_type=TransactionType.REFUND).count(),
                2,
            )

    def test_invoice_void_rules_audit_fields_items_and_isolation(self):
        from apps.accounting.models import Invoice, InvoiceItem, InvoiceItemStatus

        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        headers_b = {"HTTP_X_HOSPITAL_ID": str(self.hospital_b.id)}

        with transaction.atomic():
            with accounting_rls_context(self.hospital_a.id):
                inv_draft = Invoice.objects.create(
                    hospital_id=self.hospital_a.id,
                    patient_id=self.patient_a.id,
                    created_by_hospital_user_id=self.acc_user_a.id,
                    invoice_number="INV-P6-VOID-D",
                    subtotal=Decimal("100.00"),
                    discount=Decimal("0.00"),
                    total=Decimal("100.00"),
                    amount_paid=Decimal("0.00"),
                    status=InvoiceStatus.DRAFT,
                    issued_at=timezone.now(),
                )
                item_draft = InvoiceItem.objects.create(
                    hospital_id=self.hospital_a.id,
                    invoice=inv_draft,
                    department_id=self.dept_a.id,
                    description="Draft item",
                    quantity=1,
                    unit_price=Decimal("100.00"),
                    line_total=Decimal("100.00"),
                    status=InvoiceItemStatus.ACTIVE,
                )
                inv_paid = Invoice.objects.create(
                    hospital_id=self.hospital_a.id,
                    patient_id=self.patient_a.id,
                    created_by_hospital_user_id=self.acc_user_a.id,
                    invoice_number="INV-P6-VOID-PAID",
                    subtotal=Decimal("100.00"),
                    discount=Decimal("0.00"),
                    total=Decimal("100.00"),
                    amount_paid=Decimal("100.00"),
                    status=InvoiceStatus.PAID,
                    issued_at=timezone.now(),
                )

        # Unauthorized & cross-hospital rejected
        self.client.force_authenticate(user=self.doc_user_a)
        self.assertEqual(
            self.client.post(f"/api/accounting/invoices/{inv_draft.id}/void/", {"void_reason": "Dup"}, format="json", **headers_a).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.client.force_authenticate(user=self.acc_user_b)
        self.assertEqual(
            self.client.post(f"/api/accounting/invoices/{inv_draft.id}/void/", {"void_reason": "Dup"}, format="json", **headers_b).status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # Blank reason & PAID invoice rejected
        self.client.force_authenticate(user=self.acc_user_a)
        self.assertEqual(
            self.client.post(f"/api/accounting/invoices/{inv_draft.id}/void/", {"void_reason": "   "}, format="json", **headers_a).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.post(f"/api/accounting/invoices/{inv_paid.id}/void/", {"void_reason": "Cannot void paid"}, format="json", **headers_a).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Valid void sets VOIDED, stores void_reason/actor/voided_at, marks items VOIDED
        void_res = self.client.post(
            f"/api/accounting/invoices/{inv_draft.id}/void/",
            {"void_reason": "Created in error"},
            format="json",
            **headers_a,
        )
        self.assertEqual(void_res.status_code, status.HTTP_200_OK, void_res.data)
        self.assertEqual(void_res.data["status"], InvoiceStatus.VOIDED)
        self.assertEqual(void_res.data["void_reason"], "Created in error")
        self.assertIsNotNone(void_res.data["voided_at"])
        self.assertIsNotNone(void_res.data["voided_by_hospital_user_id"])
        self.assertEqual(void_res.data["items"][0]["status"], InvoiceItemStatus.VOIDED)

        # Repeated void rejected
        self.assertEqual(
            self.client.post(
                f"/api/accounting/invoices/{inv_draft.id}/void/",
                {"void_reason": "Again"},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_l3_3_payment_rejects_inactive_account_cancelled_visit_and_rolls_back(self):
        from apps.accounting.models import Invoice, InvoiceItem, InvoiceItemStatus, Payment, PaymentKind, PaymentMethod, Transaction
        from apps.accounting.rls import accounting_rls_context
        from apps.patients.models import PatientVisit
        from unittest.mock import patch

        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        self.client.force_authenticate(user=self.acc_user_a)

        # Create active visit + issued invoice
        visit_active = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L33-PAY-1",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        with accounting_rls_context(self.hospital_a.id):
            inv = Invoice.objects.create(
                hospital_id=self.hospital_a.id,
                patient_id=self.patient_a.id,
                patient_visit_id=visit_active.id,
                created_by_hospital_user_id=self.acc_user_a.id,
                invoice_number="INV-L33-PAY-1",
                subtotal=Decimal("300.00"),
                discount=Decimal("0.00"),
                total=Decimal("300.00"),
                amount_paid=Decimal("0.00"),
                status=InvoiceStatus.ISSUED,
                issued_at=timezone.now(),
            )
            InvoiceItem.objects.create(
                hospital_id=self.hospital_a.id,
                invoice=inv,
                department_id=self.dept_a.id,
                description="Consultation",
                quantity=1,
                unit_price=Decimal("300.00"),
                line_total=Decimal("300.00"),
                status=InvoiceItemStatus.ACTIVE,
            )
        inv_id = str(inv.id)

        # 1. Inactive account rejected with 400
        with accounting_rls_context(self.hospital_a.id):
            inactive_acct = Account.objects.create(
                hospital_id=self.hospital_a.id,
                name="Inactive Cash L33",
                account_type=AccountType.CASH,
                account_number="CASH-L33-INACT",
                opening_balance=Decimal("0.00"),
                is_active=False,
            )
        inactive_res = self.client.post(
            f"/api/accounting/invoices/{inv_id}/payments/",
            {
                "account_id": str(inactive_acct.id),
                "amount": "100.00",
                "method": PaymentMethod.CASH,
                "idempotency_key": "l33-inactive-acct",
            },
            format="json",
            **headers_a,
        )
        self.assertEqual(inactive_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("account_id", inactive_res.data)

        # 2. Simulated Transaction.objects.create failure rolls back Payment & Invoice settlement
        with accounting_rls_context(self.hospital_a.id):
            before_payments = Payment.objects.filter(hospital_id=self.hospital_a.id, kind=PaymentKind.PAYMENT).count()
            before_txs = Transaction.objects.filter(hospital_id=self.hospital_a.id).count()
        with patch("apps.accounting.services.Transaction.objects.create", side_effect=RuntimeError("Ledger down")):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    f"/api/accounting/invoices/{inv_id}/payments/",
                    {
                        "account_id": str(self.acct_a.id),
                        "amount": "100.00",
                        "method": PaymentMethod.CASH,
                        "idempotency_key": "l33-pay-rollback",
                    },
                    format="json",
                    **headers_a,
                )
        with accounting_rls_context(self.hospital_a.id):
            self.assertEqual(
                Payment.objects.filter(hospital_id=self.hospital_a.id, kind=PaymentKind.PAYMENT).count(),
                before_payments,
            )
            self.assertEqual(
                Transaction.objects.filter(hospital_id=self.hospital_a.id).count(),
                before_txs,
            )

        # 3. Payment against CANCELLED visit rejected with 400
        visit_active.status = PatientVisit.Status.CANCELLED
        visit_active.save(update_fields=["status"])
        cancelled_res = self.client.post(
            f"/api/accounting/invoices/{inv_id}/payments/",
            {
                "account_id": str(self.acct_a.id),
                "amount": "100.00",
                "method": PaymentMethod.CASH,
                "idempotency_key": "l33-cancelled-visit",
            },
            format="json",
            **headers_a,
        )
        self.assertEqual(cancelled_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("patient_visit_id", cancelled_res.data)

    def test_l3_5_cancelled_visit_blocks_invoice_create_and_issue(self):
        from datetime import datetime, timezone as dt_timezone
        from apps.patients.models import PatientVisit

        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        self.client.force_authenticate(user=self.acc_user_a)

        visit_cancel = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L35-CXL-INV",
            visit_date=datetime(2026, 12, 16, tzinfo=dt_timezone.utc),
            status=PatientVisit.Status.CANCELLED,
        )
        create_blocked = self.client.post(
            "/api/accounting/invoices/",
            {"patient_visit_id": str(visit_cancel.id)},
            format="json",
            **headers_a,
        )
        self.assertEqual(create_blocked.status_code, status.HTTP_400_BAD_REQUEST, create_blocked.data)
        self.assertIn("patient_visit_id", create_blocked.data)

        # Create draft invoice on active visit, cancel visit, then verify issue is blocked
        visit_later = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L35-LATER-CXL",
            visit_date=datetime(2026, 12, 17, tzinfo=dt_timezone.utc),
            status=PatientVisit.Status.REGISTERED,
        )
        inv_res = self.client.post(
            "/api/accounting/invoices/",
            {"patient_visit_id": str(visit_later.id)},
            format="json",
            **headers_a,
        )
        self.assertEqual(inv_res.status_code, status.HTTP_201_CREATED, inv_res.data)
        inv_id = inv_res.data["id"]

        visit_later.status = PatientVisit.Status.CANCELLED
        visit_later.save(update_fields=["status"])

        issue_blocked = self.client.post(
            f"/api/accounting/invoices/{inv_id}/issue/",
            format="json",
            **headers_a,
        )
        self.assertEqual(issue_blocked.status_code, status.HTTP_400_BAD_REQUEST, issue_blocked.data)
        self.assertIn("patient_visit_id", issue_blocked.data)

    def test_l3_5_void_second_unpaid_invoice_settles_billing_task_for_checkout(self):
        from datetime import datetime, timezone as dt_timezone
        from apps.patients.models import PatientVisit
        from apps.workflow.models import WorkflowTask
        from apps.workflow.services import WorkflowOrchestrator

        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        self.client.force_authenticate(user=self.acc_user_a)

        visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L35-VOID-SYNC",
            visit_date=datetime(2026, 12, 18, tzinfo=dt_timezone.utc),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        wf = WorkflowOrchestrator.ensure_workflow_for_visit(visit)
        billing_task, _ = WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type=DepartmentType.ACCOUNTING,
            task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT,
            idempotency_key=f"billing:{visit.id}",
            title="Billing Settlement",
            is_required=True,
            initial_status=WorkflowTask.Status.READY,
        )
        WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type=DepartmentType.CLINICAL,
            task_type=WorkflowTask.TaskType.CLINIC_CHECKOUT,
            idempotency_key=f"clinic_checkout:{visit.id}",
            title="Clinic Checkout",
            is_required=True,
            initial_status=WorkflowTask.Status.READY,
        )
        from django.db import transaction
        from apps.accounting.models import InvoiceItem, InvoiceItemStatus, PaymentMethod
        from apps.accounting.rls import accounting_rls_context

        inv1_res = self.client.post(
            "/api/accounting/invoices/",
            {"patient_visit_id": str(visit.id)},
            format="json",
            **headers_a,
        )
        self.assertEqual(inv1_res.status_code, status.HTTP_201_CREATED, inv1_res.data)
        inv1_id = inv1_res.data["id"]
        with transaction.atomic():
            with accounting_rls_context(self.hospital_a.id):
                InvoiceItem.objects.create(
                    hospital_id=self.hospital_a.id,
                    invoice_id=inv1_id,
                    department_id=self.dept_a.id,
                    description="OPD Consultation",
                    quantity=1,
                    unit_price=Decimal("200.00"),
                    line_total=Decimal("200.00"),
                    status=InvoiceItemStatus.ACTIVE,
                )
        issue1 = self.client.post(f"/api/accounting/invoices/{inv1_id}/issue/", format="json", **headers_a)
        self.assertEqual(issue1.status_code, status.HTTP_200_OK, issue1.data)

        inv2_res = self.client.post(
            "/api/accounting/invoices/",
            {"patient_visit_id": str(visit.id), "allow_multiple": True},
            format="json",
            **headers_a,
        )
        self.assertEqual(inv2_res.status_code, status.HTTP_201_CREATED, inv2_res.data)
        inv2_id = inv2_res.data["id"]

        # Paying inv1 does NOT settle billing because inv2 is still DRAFT
        pay1 = self.client.post(
            f"/api/accounting/invoices/{inv1_id}/payments/",
            {
                "account_id": str(self.acct_a.id),
                "amount": "200.00",
                "method": PaymentMethod.CASH,
                "idempotency_key": "l35-void-sync-pay1",
            },
            format="json",
            **headers_a,
        )
        self.assertEqual(pay1.status_code, status.HTTP_201_CREATED, pay1.data)
        billing_task.refresh_from_db()
        self.assertEqual(billing_task.status, WorkflowTask.Status.READY)

        # Voiding unpaid inv2 leaves only PAID inv1 -> completes BILLING_SETTLEMENT
        void2 = self.client.post(
            f"/api/accounting/invoices/{inv2_id}/void/",
            {"void_reason": "Duplicate draft invoice"},
            format="json",
            **headers_a,
        )
        self.assertEqual(void2.status_code, status.HTTP_200_OK, void2.data)
        billing_task.refresh_from_db()
        self.assertEqual(billing_task.status, WorkflowTask.Status.COMPLETED)

        # Checkout now succeeds cleanly without manual override
        WorkflowOrchestrator.checkout_visit(visit.id, reason="L3.5 void settlement checkout")
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.COMPLETED)

    def test_l3_7_cancelled_visit_blocks_discount_and_charge_posting(self):
        from datetime import datetime, timezone as dt_timezone
        from django.db import transaction
        from rest_framework.exceptions import ValidationError as DRFValidationError
        from apps.accounting.models import Invoice, InvoiceStatus
        from apps.accounting.rls import accounting_rls_context
        from apps.accounting.services import (
            post_consultation_to_invoice,
            post_medicine_sale_to_invoice,
            post_test_order_to_invoice,
            update_draft_invoice_discount,
        )
        from apps.clinic.models import Consultation, Prescription
        from apps.diagnostic.models import TestOrder
        from apps.doctors.models import Doctor, DoctorDepartment
        from apps.patients.models import PatientVisit
        from apps.pharmacy.models import MedicineSale

        visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L37-CXL-CHG",
            visit_date=datetime(2026, 12, 19, tzinfo=dt_timezone.utc),
            status=PatientVisit.Status.REGISTERED,
        )
        with transaction.atomic():
            with accounting_rls_context(self.hospital_a.id):
                draft_inv = Invoice.objects.create(
                    hospital_id=self.hospital_a.id,
                    patient_id=self.patient_a.id,
                    patient_visit_id=visit.id,
                    invoice_number="INV-L37-CXL-CHG",
                    subtotal=Decimal("0.00"),
                    discount=Decimal("0.00"),
                    total=Decimal("0.00"),
                    amount_paid=Decimal("0.00"),
                    status=InvoiceStatus.DRAFT,
                    issued_at=datetime(2026, 12, 19, tzinfo=dt_timezone.utc),
                    created_by_hospital_user_id=uuid.uuid4(),
                )
        doc_dept = DoctorDepartment.objects.create(hospital=self.hospital_a, name="L37 Doc Dept")
        doc = Doctor.objects.create(
            hospital=self.hospital_a,
            department=doc_dept,
            doctor_code="DOC-L37-ACC",
            first_name="Cancel",
            last_name="Guard",
            phone="01726009911",
            consultation_fee=Decimal("500.00"),
        )
        cons = Consultation.objects.create(
            hospital=self.hospital_a,
            patient_visit=visit,
            doctor=doc,
            status=Consultation.Status.IN_PROGRESS,
        )
        rx = Prescription.objects.create(hospital=self.hospital_a, consultation=cons)
        sale = MedicineSale.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            prescription=rx,
            sale_number="SALE-L37-CXL",
            sale_date=datetime(2026, 12, 19, tzinfo=dt_timezone.utc),
            subtotal=Decimal("100.00"),
            discount=Decimal("0.00"),
            total_amount=Decimal("100.00"),
            status=MedicineSale.Status.COMPLETED,
        )
        order = TestOrder.objects.create(
            hospital_id=self.hospital_a.id,
            patient=self.patient_a,
            patient_visit=visit,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )

        # Cancel visit and verify all four accounting services fail closed
        visit.status = PatientVisit.Status.CANCELLED
        visit.save(update_fields=["status"])

        with self.assertRaises(DRFValidationError):
            update_draft_invoice_discount(
                invoice_id=draft_inv.id,
                hospital_id=self.hospital_a.id,
                discount=Decimal("10.00"),
            )
        with self.assertRaises(DRFValidationError):
            post_consultation_to_invoice(
                consultation_id=cons.id,
                invoice_id=draft_inv.id,
                department_id=self.dept_a.id,
            )
        with self.assertRaises(DRFValidationError):
            post_test_order_to_invoice(
                test_order=order,
                invoice_id=draft_inv.id,
                department_id=self.dept_a.id,
            )
        with self.assertRaises(DRFValidationError):
            post_medicine_sale_to_invoice(
                medicine_sale_id=sale.id,
                invoice_id=draft_inv.id,
                department_id=self.dept_a.id,
            )

    def test_l4_1_malformed_query_params_return_400(self):
        """Malformed UUID or date filter params on expenses/invoices return 400, not 500."""
        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        self.client.force_authenticate(user=self.acc_user_a)

        for param in (
            "expense_category_id=not-a-uuid",
            "account_id=not-a-uuid",
            "date_from=not-a-date",
            "date_to=2026-99-99",
        ):
            res = self.client.get(f"/api/accounting/expenses/?{param}", **headers_a)
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, f"{param}: {res.data}")

        inv_res = self.client.get("/api/accounting/invoices/?patient_visit_id=not-a-uuid", **headers_a)
        self.assertEqual(inv_res.status_code, status.HTTP_400_BAD_REQUEST, inv_res.data)





