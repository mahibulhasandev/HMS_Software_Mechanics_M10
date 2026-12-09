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
