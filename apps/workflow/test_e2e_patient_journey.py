import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounting.models import Account, AccountType, InvoiceStatus, PaymentStatus, Transaction
from apps.accounting.rls import accounting_rls_context
from apps.accounting.services import (
    create_visit_invoice,
    issue_invoice,
    post_consultation_to_invoice,
    post_medicine_sale_to_invoice,
    post_test_order_to_invoice,
    record_invoice_payment,
)
from apps.clinic.models import Appointment, Consultation, Diagnosis, Prescription, PrescriptionItem
from apps.core.models import (
    ApprovalStatus,
    Department,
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
from apps.pharmacy.models import (
    Manufacturer,
    Medicine,
    MedicineBatch,
    MedicineCategory,
    MedicineSale,
    Supplier,
)
from apps.workflow.models import WorkflowInstance, WorkflowTask

User = get_user_model()


class EndToEndPatientJourneyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.hospital = Hospital.objects.create(
            registration_number="HOSP-E2E-01",
            name="E2E General Hospital",
            address="Dhaka",
            phone="01711000001",
        )
        cls.clinical_dept = Department.objects.create(
            hospital=cls.hospital,
            name="OPD Clinical",
            department_type=DepartmentType.CLINICAL,
        )
        cls.diag_dept = Department.objects.create(
            hospital=cls.hospital,
            name="Diagnostics",
            department_type=DepartmentType.DIAGNOSTIC,
        )
        cls.pharm_dept = Department.objects.create(
            hospital=cls.hospital,
            name="Pharmacy",
            department_type=DepartmentType.PHARMACY,
        )

        # Users & Employees
        cls.rec_user = User.objects.create_user(email="rec.e2e@hms.org", password="Password123!")
        cls.rec_emp = Employee.objects.create(
            user=cls.rec_user,
            hospital=cls.hospital,
            employee_id="REC-E2E",
            designation="Receptionist",
            role=EmployeeRole.RECEPTIONIST,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.doc_user = User.objects.create_user(email="doc.e2e@hms.org", password="Password123!")
        cls.doc_emp = Employee.objects.create(
            user=cls.doc_user,
            hospital=cls.hospital,
            department=cls.clinical_dept,
            employee_id="DOC-E2E",
            designation="Senior Physician",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.tech_user = User.objects.create_user(email="tech.e2e@hms.org", password="Password123!")
        cls.tech_emp = Employee.objects.create(
            user=cls.tech_user,
            hospital=cls.hospital,
            department=cls.diag_dept,
            employee_id="TECH-E2E",
            designation="Lab Tech",
            role=EmployeeRole.LAB_TECHNICIAN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.pharm_user = User.objects.create_user(email="pharm.e2e@hms.org", password="Password123!")
        cls.pharm_emp = Employee.objects.create(
            user=cls.pharm_user,
            hospital=cls.hospital,
            department=cls.pharm_dept,
            employee_id="PHM-E2E",
            designation="Pharmacist",
            role=EmployeeRole.PHARMACIST,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.cashier_user = User.objects.create_user(email="cash.e2e@hms.org", password="Password123!")
        cls.cashier_emp = Employee.objects.create(
            user=cls.cashier_user,
            hospital=cls.hospital,
            employee_id="CSH-E2E",
            designation="Accountant",
            role=EmployeeRole.ACCOUNTANT,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        cls.doc_dept = DoctorDepartment.objects.create(hospital=cls.hospital, name="Medicine")
        cls.doctor = Doctor.objects.create(
            hospital=cls.hospital,
            department=cls.doc_dept,
            employee=cls.doc_emp,
            doctor_code="D-E2E",
            first_name="Amina",
            last_name="Rahman",
            gender=Doctor.Gender.FEMALE,
            phone="+8801711000010",
            status=Doctor.Status.ACTIVE,
            consultation_fee=Decimal("500.00"),
            follow_up_fee=Decimal("300.00"),
        )

        # Pharmacy catalog
        cls.med_cat = MedicineCategory.objects.create(hospital=cls.hospital, name="Analgesics")
        cls.med_mfg = Manufacturer.objects.create(hospital=cls.hospital, name="Square")
        cls.med_sup = Supplier.objects.create(hospital=cls.hospital, name="MedSupp", phone="+8801711000020")
        cls.medicine = Medicine.objects.create(
            hospital=cls.hospital,
            category=cls.med_cat,
            manufacturer=cls.med_mfg,
            medicine_code="MED-E2E-1",
            name="Napa 500",
            generic_name="Paracetamol",
            medicine_type=Medicine.MedicineType.TABLET,
            strength="500mg",
            purchase_price=Decimal("5.00"),
            selling_price=Decimal("10.00"),
            reorder_level=10,
            is_active=True,
        )
        cls.batch = MedicineBatch.objects.create(
            hospital=cls.hospital,
            medicine=cls.medicine,
            supplier=cls.med_sup,
            batch_number="BATCH-E2E-1",
            expiry_date=timezone.localdate() + datetime.timedelta(days=365),
            purchase_price=Decimal("5.00"),
            selling_price=Decimal("10.00"),
            quantity_received=100,
            quantity_available=100,
        )

        # Diagnostic catalog
        cls.test_cat = TestCategory.objects.create(hospital_id=cls.hospital.id, name="Hematology")
        cls.diag_test = DiagnosticTest.objects.create(
            hospital_id=cls.hospital.id,
            category=cls.test_cat,
            test_code="CBC-E2E",
            name="Complete Blood Count",
            price=Decimal("400.00"),
            turnaround_hours=4,
        )

        # Accounting cash account
        with transaction.atomic():
            with accounting_rls_context(cls.hospital.id):
                cls.cash_account = Account.objects.create(
                    hospital_id=cls.hospital.id,
                    name="Main Cash E2E",
                    account_type=AccountType.CASH,
                    account_number="CASH-E2E-01",
                    opening_balance=Decimal("0.00"),
                    is_active=True,
                )

    def setUp(self):
        self.client = APIClient()

    def test_complete_12_stage_patient_journey_with_billing_and_followup(self):
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital.id)}

        # 1. Patient Registration
        self.client.force_authenticate(user=self.rec_user)
        pat_res = self.client.post(
            "/api/patients/",
            {
                "hospital": str(self.hospital.id),
                "patient_number": "PAT-E2E-001",
                "first_name": "Karim",
                "last_name": "Uddin",
                "gender": "male",
                "date_of_birth": "1991-03-15",
                "phone": "01711000099",
            },
            format="json",
            **headers,
        )
        self.assertEqual(pat_res.status_code, status.HTTP_201_CREATED, pat_res.data)
        patient_id = pat_res.data["id"]

        # 2. Appointment Creation (confirmed)
        appt = Appointment.objects.create(
            hospital=self.hospital,
            doctor=self.doctor,
            patient_id=patient_id,
            appointment_date=timezone.localdate(),
            appointment_time=datetime.time(10, 0),
            status=Appointment.Status.CONFIRMED,
        )

        # 3. Check-in -> PatientVisit (and verify idempotency)
        chk1 = self.client.post(f"/api/clinic/appointments/{appt.id}/check-in/", **headers)
        self.assertEqual(chk1.status_code, status.HTTP_200_OK, chk1.data)
        visit_id = chk1.data["patient_visit"]["id"]

        chk2 = self.client.post(f"/api/clinic/appointments/{appt.id}/check-in/", **headers)
        self.assertEqual(chk2.status_code, status.HTTP_200_OK)
        self.assertEqual(chk2.data["patient_visit"]["id"], visit_id)

        # 4. Doctor Queue -> Start Consultation
        self.client.force_authenticate(user=self.doc_user)
        q_res = self.client.get("/api/clinic/doctor-queue/?status=waiting", **headers)
        self.assertEqual(q_res.status_code, status.HTTP_200_OK)
        self.assertTrue(any(row["patient_visit_id"] == visit_id for row in q_res.data))

        cons_res = self.client.post(
            "/api/clinic/consultations/",
            {
                "hospital": str(self.hospital.id),
                "doctor": str(self.doctor.id),
                "patient_visit": visit_id,
                "appointment": str(appt.id),
                "complaints": "Persistent fever",
            },
            format="json",
            **headers,
        )
        self.assertEqual(cons_res.status_code, status.HTTP_201_CREATED, cons_res.data)
        cons_id = cons_res.data["id"]

        # 5. Diagnosis + Prescription + Diagnostic TestOrder
        Diagnosis.objects.create(
            hospital=self.hospital,
            consultation_id=cons_id,
            diagnosis_name="Acute Febrile Illness",
            diagnosis_type=Diagnosis.DiagnosisType.PRIMARY,
        )
        rx = Prescription.objects.create(hospital=self.hospital, consultation_id=cons_id)
        rx_item = PrescriptionItem.objects.create(
            hospital=self.hospital,
            prescription=rx,
            medicine_id=self.medicine.id,
            dosage="500mg",
            frequency="BD",
            duration_days=5,
            quantity=10,
        )

        self.client.force_authenticate(user=self.tech_user)
        order_res = self.client.post(
            "/api/diagnostic/test-orders/",
            {
                "hospital_id": str(self.hospital.id),
                "patient": patient_id,
                "patient_visit": visit_id,
                "source_type": TestOrder.SourceType.INTERNAL_PRESCRIPTION,
                "internal_prescription": str(rx.id),
            },
            format="json",
            **headers,
        )
        self.assertEqual(order_res.status_code, status.HTTP_201_CREATED, order_res.data)
        order_id = order_res.data["id"]
        order = TestOrder.objects.get(id=order_id)
        order_item = TestOrderItem.objects.create(
            hospital_id=self.hospital.id,
            test_order_id=order_id,
            diagnostic_test=self.diag_test,
            price_at_order=self.diag_test.price,
        )

        # 6. Complete Consultation -> Conditional parallel tasks (Pharmacy, Diagnostic, Billing)
        self.client.force_authenticate(user=self.doc_user)
        comp_res = self.client.post(f"/api/clinic/consultations/{cons_id}/complete/", **headers)
        self.assertEqual(comp_res.status_code, status.HTTP_200_OK, comp_res.data)

        pharm_task = WorkflowTask.objects.get(patient_visit_id=visit_id, task_type=WorkflowTask.TaskType.PHARMACY_DISPENSE)
        diag_task = WorkflowTask.objects.get(patient_visit_id=visit_id, task_type=WorkflowTask.TaskType.DIAGNOSTIC_ORDER)
        bill_task = WorkflowTask.objects.get(patient_visit_id=visit_id, task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT)
        self.assertEqual(pharm_task.status, WorkflowTask.Status.READY)
        self.assertEqual(diag_task.status, WorkflowTask.Status.READY)
        self.assertEqual(bill_task.status, WorkflowTask.Status.READY)

        # 7. Diagnostic Processing & Completion
        self.client.force_authenticate(user=self.tech_user)
        col_res = self.client.post(f"/api/diagnostic/test-order-items/{order_item.id}/collect-sample/", **headers)
        self.assertEqual(col_res.status_code, status.HTTP_200_OK)
        order_item.status = TestOrderItem.Status.COMPLETED
        order_item.save(update_fields=["status"])
        sync_test_order_status(order_id, self.hospital.id)

        # 8. Pharmacy Dispensing
        self.client.force_authenticate(user=self.pharm_user)
        disp_res = self.client.post(
            "/api/pharmacy/prescriptions/dispense/",
            {
                "prescription_id": str(rx.id),
                "items": [{"prescription_item_id": str(rx_item.id), "batch_id": str(self.batch.id), "quantity": 10}],
            },
            format="json",
            **headers,
        )
        self.assertEqual(disp_res.status_code, status.HTTP_201_CREATED, disp_res.data)
        sale = MedicineSale.objects.get(prescription_id=rx.id)

        # Diagnostic and Pharmacy complete, but Visit remains IN_PROGRESS due to BILLING_SETTLEMENT
        visit = PatientVisit.objects.get(id=visit_id)
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)

        # 9. Accounting Invoice, Charge Posting (500 + 400 + 100 = 1000.00), Issue, Partial & Full Payment
        inv = create_visit_invoice(
            hospital_id=self.hospital.id,
            patient_visit_id=visit.id,
            created_by_hospital_user_id=self.cashier_emp.id,
        )
        post_consultation_to_invoice(consultation_id=cons_id, invoice_id=inv.id, department_id=self.clinical_dept.id)
        post_test_order_to_invoice(test_order=order, invoice_id=inv.id, department_id=self.diag_dept.id)
        post_medicine_sale_to_invoice(medicine_sale_id=sale.id, invoice_id=inv.id, department_id=self.pharm_dept.id)
        inv = issue_invoice(invoice_id=inv.id, hospital_id=self.hospital.id)
        self.assertEqual(inv.total, Decimal("1000.00"))

        # Partial payment -> visit stays IN_PROGRESS
        p1, _ = record_invoice_payment(
            hospital_id=self.hospital.id,
            invoice_id=inv.id,
            account_id=self.cash_account.id,
            amount=Decimal("400.00"),
            method="cash",
            received_by_hospital_user_id=self.cashier_emp.id,
            idempotency_key="e2e-pay-1",
        )
        self.assertEqual(p1.status, PaymentStatus.COMPLETED)
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)

        # Full remaining payment -> 10 & 11. Billing settles -> Workflow & PatientVisit COMPLETED
        p2, _ = record_invoice_payment(
            hospital_id=self.hospital.id,
            invoice_id=inv.id,
            account_id=self.cash_account.id,
            amount=Decimal("600.00"),
            method="card",
            received_by_hospital_user_id=self.cashier_emp.id,
            idempotency_key="e2e-pay-2",
        )
        self.assertEqual(p2.status, PaymentStatus.COMPLETED)

        with accounting_rls_context(self.hospital.id):
            inv.refresh_from_db()
            self.assertEqual(inv.status, InvoiceStatus.PAID)
            self.assertEqual(Transaction.objects.filter(hospital_id=self.hospital.id).count(), 2)

        visit.refresh_from_db()
        bill_task.refresh_from_db()
        wf = WorkflowInstance.objects.get(patient_visit=visit)
        self.assertEqual(bill_task.status, WorkflowTask.Status.COMPLETED)
        # Explicit Clinic Checkout gate: visit stays in_progress until Receptionist checks out
        self.assertEqual(wf.status, WorkflowInstance.Status.ACTIVE)
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)

        # Unauthorized role (Doctor) cannot perform clinic checkout
        self.client.force_authenticate(user=self.doc_user)
        unauth_chk = self.client.post(f"/api/patient-visits/{visit.id}/checkout/", **headers)
        self.assertEqual(unauth_chk.status_code, status.HTTP_403_FORBIDDEN)

        # Receptionist performs explicit Clinic Checkout
        self.client.force_authenticate(user=self.rec_user)
        co_res = self.client.post(f"/api/patient-visits/{visit.id}/checkout/", **headers)
        self.assertEqual(co_res.status_code, status.HTTP_200_OK, co_res.data)

        # Duplicate checkout is rejected
        dup_co = self.client.post(f"/api/patient-visits/{visit.id}/checkout/", **headers)
        self.assertEqual(dup_co.status_code, status.HTTP_400_BAD_REQUEST)

        visit.refresh_from_db()
        wf.refresh_from_db()
        self.assertEqual(wf.status, WorkflowInstance.Status.COMPLETED)
        self.assertEqual(visit.status, PatientVisit.Status.COMPLETED)

        # 12. Optional Follow-up -> New Appointment & New PatientVisit (original visit stays COMPLETED)
        followup_appt = Appointment.objects.create(
            hospital=self.hospital,
            doctor=self.doctor,
            patient_id=patient_id,
            appointment_date=timezone.localdate() + datetime.timedelta(days=7),
            appointment_time=datetime.time(11, 0),
            status=Appointment.Status.CONFIRMED,
        )
        self.client.force_authenticate(user=self.rec_user)
        fu_chk = self.client.post(f"/api/clinic/appointments/{followup_appt.id}/check-in/", **headers)
        self.assertEqual(fu_chk.status_code, status.HTTP_200_OK, fu_chk.data)
        new_visit_id = fu_chk.data["patient_visit"]["id"]
        self.assertNotEqual(new_visit_id, str(visit.id))

        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.COMPLETED)
        self.assertEqual(PatientVisit.objects.get(id=new_visit_id).status, PatientVisit.Status.REGISTERED)

    def test_direct_accounting_journey_without_diagnostic_or_pharmacy(self):
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital.id)}
        patient = Patient.objects.create(
            hospital=self.hospital,
            patient_number="PAT-E2E-DIRECT",
            first_name="Direct",
            last_name="Billing",
            gender="female",
            phone="01711000088",
        )
        appt = Appointment.objects.create(
            hospital=self.hospital,
            doctor=self.doctor,
            patient=patient,
            appointment_date=timezone.localdate(),
            appointment_time=datetime.time(14, 0),
            status=Appointment.Status.CONFIRMED,
        )
        self.client.force_authenticate(user=self.rec_user)
        chk = self.client.post(f"/api/clinic/appointments/{appt.id}/check-in/", **headers)
        visit_id = chk.data["patient_visit"]["id"]

        self.client.force_authenticate(user=self.doc_user)
        cons_res = self.client.post(
            "/api/clinic/consultations/",
            {
                "hospital": str(self.hospital.id),
                "doctor": str(self.doctor.id),
                "patient_visit": visit_id,
                "appointment": str(appt.id),
                "complaints": "Routine checkup",
            },
            format="json",
            **headers,
        )
        cons_id = cons_res.data["id"]
        self.client.post(f"/api/clinic/consultations/{cons_id}/complete/", **headers)

        self.assertFalse(WorkflowTask.objects.filter(patient_visit_id=visit_id, task_type=WorkflowTask.TaskType.DIAGNOSTIC_ORDER).exists())
        self.assertFalse(WorkflowTask.objects.filter(patient_visit_id=visit_id, task_type=WorkflowTask.TaskType.PHARMACY_DISPENSE).exists())
        self.assertTrue(WorkflowTask.objects.filter(patient_visit_id=visit_id, task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT).exists())

        inv = create_visit_invoice(
            hospital_id=self.hospital.id,
            patient_visit_id=visit_id,
            created_by_hospital_user_id=self.cashier_emp.id,
        )
        post_consultation_to_invoice(consultation_id=cons_id, invoice_id=inv.id, department_id=self.clinical_dept.id)
        inv = issue_invoice(invoice_id=inv.id, hospital_id=self.hospital.id)

        # Checkout blocked while invoice is unpaid
        self.client.force_authenticate(user=self.rec_user)
        blocked_co = self.client.post(f"/api/patient-visits/{visit_id}/checkout/", **headers)
        self.assertEqual(blocked_co.status_code, status.HTTP_400_BAD_REQUEST)

        record_invoice_payment(
            hospital_id=self.hospital.id,
            invoice_id=inv.id,
            account_id=self.cash_account.id,
            amount=Decimal("500.00"),
            method="cash",
            received_by_hospital_user_id=self.cashier_emp.id,
            idempotency_key="direct-pay-1",
        )
        self.assertEqual(PatientVisit.objects.get(id=visit_id).status, PatientVisit.Status.IN_PROGRESS)

        co_ok = self.client.post(f"/api/patient-visits/{visit_id}/checkout/", **headers)
        self.assertEqual(co_ok.status_code, status.HTTP_200_OK, co_ok.data)
        self.assertEqual(PatientVisit.objects.get(id=visit_id).status, PatientVisit.Status.COMPLETED)

    def test_checkout_permissions_hospital_context_and_due_policy(self):
        from unittest.mock import patch
        from rest_framework.test import APIRequestFactory
        from apps.hospitals.models import Hospital
        from apps.patients.permissions import CanCheckoutPatientVisit

        other_hospital = Hospital.objects.create(
            registration_number="HOSP-E2E-OTHER",
            name="Other Hospital",
            address="Chattogram",
            phone="01711000099",
        )
        patient = Patient.objects.create(
            hospital=self.hospital,
            patient_number="PAT-E2E-CHK-PERM",
            first_name="Perm",
            last_name="Check",
            gender="male",
            phone="01711000077",
        )
        appt = Appointment.objects.create(
            hospital=self.hospital,
            doctor=self.doctor,
            patient=patient,
            appointment_date=timezone.localdate(),
            appointment_time=datetime.time(15, 0),
            status=Appointment.Status.CONFIRMED,
        )
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital.id)}
        self.client.force_authenticate(user=self.rec_user)
        chk = self.client.post(f"/api/clinic/appointments/{appt.id}/check-in/", **headers)
        visit_id = chk.data["patient_visit"]["id"]
        visit = PatientVisit.objects.get(id=visit_id)

        self.client.force_authenticate(user=self.doc_user)
        cons_res = self.client.post(
            "/api/clinic/consultations/",
            {
                "hospital": str(self.hospital.id),
                "doctor": str(self.doctor.id),
                "patient_visit": visit_id,
                "appointment": str(appt.id),
                "complaints": "Checkout permission check",
            },
            format="json",
            **headers,
        )
        cons_id = cons_res.data["id"]
        self.client.post(f"/api/clinic/consultations/{cons_id}/complete/", **headers)

        inv = create_visit_invoice(
            hospital_id=self.hospital.id,
            patient_visit_id=visit_id,
            created_by_hospital_user_id=self.cashier_emp.id,
        )
        post_consultation_to_invoice(
            consultation_id=cons_id,
            invoice_id=inv.id,
            department_id=self.clinical_dept.id,
        )
        inv = issue_invoice(invoice_id=inv.id, hospital_id=self.hospital.id)

        # Partial payment leaves invoice PARTIALLY_PAID -> existing due policy blocks checkout
        record_invoice_payment(
            hospital_id=self.hospital.id,
            invoice_id=inv.id,
            account_id=self.cash_account.id,
            amount=Decimal("200.00"),
            method="cash",
            received_by_hospital_user_id=self.cashier_emp.id,
            idempotency_key="chk-perm-partial",
        )
        self.client.force_authenticate(user=self.rec_user)
        partial_co = self.client.post(f"/api/patient-visits/{visit_id}/checkout/", **headers)
        self.assertEqual(partial_co.status_code, status.HTTP_400_BAD_REQUEST)

        # Settle remaining balance -> ready for checkout
        record_invoice_payment(
            hospital_id=self.hospital.id,
            invoice_id=inv.id,
            account_id=self.cash_account.id,
            amount=Decimal("300.00"),
            method="cash",
            received_by_hospital_user_id=self.cashier_emp.id,
            idempotency_key="chk-perm-final",
        )

        # 1. Superuser without X-Hospital-ID -> denied (403)
        superuser = User.objects.create_superuser(email="super.chk@hms.org", password="Password123!")
        self.client.force_authenticate(user=superuser)
        no_hdr = self.client.post(f"/api/patient-visits/{visit_id}/checkout/")
        self.assertEqual(no_hdr.status_code, status.HTTP_403_FORBIDDEN)

        # 2. Superuser with mismatched X-Hospital-ID -> denied (404 from queryset + False on object perm)
        wrong_hdr = self.client.post(
            f"/api/patient-visits/{visit_id}/checkout/",
            HTTP_X_HOSPITAL_ID=str(other_hospital.id),
        )
        self.assertIn(wrong_hdr.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))
        factory = APIRequestFactory()
        req_mismatch = factory.post(
            f"/api/patient-visits/{visit_id}/checkout/",
            HTTP_X_HOSPITAL_ID=str(other_hospital.id),
        )
        req_mismatch.user = superuser
        req_mismatch.query_params = {}
        self.assertFalse(CanCheckoutPatientVisit().has_object_permission(req_mismatch, None, visit))

        # 3. Generic staff user without Employee role -> denied (403); Employee unavailable -> fail closed
        staff_user = User.objects.create_user(email="staff.chk@hms.org", password="Password123!", is_staff=True)
        self.client.force_authenticate(user=staff_user)
        staff_res = self.client.post(f"/api/patient-visits/{visit_id}/checkout/", **headers)
        self.assertEqual(staff_res.status_code, status.HTTP_403_FORBIDDEN)
        with patch("apps.patients.permissions.get_employee_model_and_enums", return_value=(None, None, None, None)):
            req_staff = factory.post(f"/api/patient-visits/{visit_id}/checkout/", **headers)
            req_staff.user = staff_user
            req_staff.query_params = {}
            self.assertFalse(CanCheckoutPatientVisit().has_permission(req_staff, None))

        # 4. Authorized receptionist -> allowed (200) & completes PatientVisit via try_complete_visit()
        self.client.force_authenticate(user=self.rec_user)
        ok_res = self.client.post(f"/api/patient-visits/{visit_id}/checkout/", **headers)
        self.assertEqual(ok_res.status_code, status.HTTP_200_OK, ok_res.data)
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.COMPLETED)

    def test_workflow_e_admin_onboarding_approval_role_and_department_access(self):
        """
        Workflow E: Hospital Admin -> Employee Onboard (Pending) -> Approve ->
        DoctorDepartment + Doctor Profile Creation -> Authorized Department Access
        & Cross-Hospital Isolation.
        """
        admin_user = User.objects.create_user(email="admin.wf_e@hms.org", password="Password123!")
        Employee.objects.create(
            user=admin_user,
            hospital=self.hospital,
            department=self.clinical_dept,
            employee_id="ADM-WFE-1",
            designation="Hospital Admin",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        other_hospital = Hospital.objects.create(
            registration_number="HOSP-WFE-OTHER",
            name="Other WFE Hospital",
            address="Sylhet",
            phone="01788000099",
        )
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital.id)}
        self.client.force_authenticate(user=admin_user)

        # 1. Onboard pending doctor employee
        onboard_res = self.client.post(
            "/api/employees/onboard/",
            {
                "first_name": "Nadia",
                "last_name": "Karim",
                "email": "nadia.wfe@hms.org",
                "phone": "+8801788000001",
                "password": "StrongStaffPassword123!",
                "employee_id": "DOC-WFE-01",
                "designation": "Cardiologist",
                "department": str(self.clinical_dept.id),
                "role": EmployeeRole.DOCTOR,
                "auto_approve": False,
            },
            format="json",
            **headers,
        )
        self.assertEqual(onboard_res.status_code, status.HTTP_201_CREATED, onboard_res.data)
        emp_id = onboard_res.data["employee"]["id"]

        # 2. Pending employee cannot access clinical or doctor-department endpoints
        new_doc_user = User.objects.get(email="nadia.wfe@hms.org")
        self.client.force_authenticate(user=new_doc_user)
        self.assertEqual(
            self.client.get("/api/clinic/doctor-queue/", **headers).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # 3. Hospital Admin approves employee, creates DoctorDepartment, and creates Doctor profile
        self.client.force_authenticate(user=admin_user)
        approve_res = self.client.post(f"/api/employees/{emp_id}/approve/", **headers)
        self.assertEqual(approve_res.status_code, status.HTTP_200_OK, approve_res.data)

        dd_res = self.client.post(
            "/api/admin/doctor-departments/",
            {"name": "Cardiology WFE"},
            format="json",
            **headers,
        )
        self.assertEqual(dd_res.status_code, status.HTTP_201_CREATED, dd_res.data)

        doc_res = self.client.post(
            "/api/doctors/",
            {
                "department": dd_res.data["id"],
                "employee": emp_id,
                "doctor_code": "DOC-WFE-PROF-1",
                "first_name": "Nadia",
                "last_name": "Karim",
                "gender": "female",
                "phone": "+8801788000001",
                "consultation_fee": "700.00",
                "follow_up_fee": "350.00",
                "status": "active",
            },
            format="json",
            **headers,
        )
        self.assertEqual(doc_res.status_code, status.HTTP_201_CREATED, doc_res.data)

        # 4. Approved doctor can access doctor queue in own hospital, but not pharmacy or other hospital
        self.client.force_authenticate(user=new_doc_user)
        self.assertEqual(
            self.client.get("/api/clinic/doctor-queue/", **headers).status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.get("/api/pharmacy/medicines/", **headers).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(
                "/api/clinic/doctor-queue/",
                HTTP_X_HOSPITAL_ID=str(other_hospital.id),
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_checkout_creates_missing_clinic_checkout_task_without_name_error(self):
        """
        Regression test for Clinic checkout when CLINIC_CHECKOUT task was not
        pre-created (exercises WorkflowOrchestrator.checkout_visit line creating
        CLINIC_CHECKOUT with DepartmentType.CLINICAL).
        """
        patient = Patient.objects.create(
            hospital=self.hospital,
            patient_number="PAT-CHK-MISS-1",
            first_name="Checkout",
            last_name="Regression",
            gender=Patient.Gender.FEMALE,
            phone="01711000999",
        )
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital.id)}
        self.client.force_authenticate(user=self.rec_user)
        visit_res = self.client.post(
            "/api/patient-visits/",
            {
                "hospital": str(self.hospital.id),
                "patient": str(patient.id),
                "visit_type": PatientVisit.VisitType.OPD,
                "visit_date": timezone.now().isoformat(),
                "chief_complaint": "Walk-in checkout regression",
            },
            format="json",
            **headers,
        )
        self.assertEqual(visit_res.status_code, status.HTTP_201_CREATED, visit_res.data)
        visit_id = visit_res.data["id"]

        workflow = WorkflowInstance.objects.get(patient_visit_id=visit_id)

        inv = create_visit_invoice(
            hospital_id=self.hospital.id,
            patient_visit_id=visit_id,
            created_by_hospital_user_id=self.cashier_emp.id,
        )
        from apps.accounting.models import InvoiceItem, InvoiceItemStatus

        with accounting_rls_context(self.hospital.id):
            InvoiceItem.objects.create(
                hospital_id=self.hospital.id,
                invoice=inv,
                department_id=self.clinical_dept.id,
                description="OPD Fee",
                quantity=1,
                unit_price=Decimal("200.00"),
                line_total=Decimal("200.00"),
                status=InvoiceItemStatus.ACTIVE,
            )
            inv.subtotal = Decimal("200.00")
            inv.total = Decimal("200.00")
            inv.save(update_fields=["subtotal", "total"])
        inv = issue_invoice(invoice_id=inv.id, hospital_id=self.hospital.id)
        record_invoice_payment(
            hospital_id=self.hospital.id,
            invoice_id=inv.id,
            account_id=self.cash_account.id,
            amount=Decimal("200.00"),
            method="cash",
            received_by_hospital_user_id=self.cashier_emp.id,
            idempotency_key="chk-missing-task-pay",
        )

        # Complete remaining non-checkout tasks after payment so CLINIC_CHECKOUT is absent
        WorkflowTask.objects.filter(workflow=workflow).exclude(
            task_type=WorkflowTask.TaskType.CLINIC_CHECKOUT
        ).update(status=WorkflowTask.Status.COMPLETED)
        WorkflowTask.objects.filter(
            workflow=workflow, task_type=WorkflowTask.TaskType.CLINIC_CHECKOUT
        ).delete()
        checkout_res = self.client.post(f"/api/patient-visits/{visit_id}/checkout/", **headers)
        self.assertEqual(checkout_res.status_code, status.HTTP_200_OK, checkout_res.data)
        visit = PatientVisit.objects.get(pk=visit_id)
        self.assertEqual(visit.status, PatientVisit.Status.COMPLETED)
        self.assertTrue(
            WorkflowTask.objects.filter(
                workflow=workflow,
                task_type=WorkflowTask.TaskType.CLINIC_CHECKOUT,
                status=WorkflowTask.Status.COMPLETED,
                department_type=DepartmentType.CLINICAL,
            ).exists()
        )
