import datetime
from decimal import Decimal
import uuid

from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.core.models import (
    ApprovalStatus,
    Department,
    DepartmentType,
    Employee,
    EmployeeRole,
    EmploymentStatus,
    User,
)
from apps.hospitals.models import Hospital
from apps.patients.models import Patient, PatientVisit
from apps.doctors.models import Doctor, DoctorDepartment, DoctorSpecialization
from apps.clinic.models import (
    Appointment,
    Consultation,
    DoctorSchedule,
    Prescription,
    PrescriptionItem,
)
from apps.pharmacy.models import (
    Manufacturer,
    Medicine,
    MedicineBatch,
    MedicineCategory,
    MedicineSale,
    MedicineSaleItem,
    StockTransaction,
    Supplier,
)
from apps.pharmacy.services import (
    dispense_prescription,
    get_prescription_dispensing_summary,
)


class PharmacyClinicIntegrationTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Hospital A (Primary Tenant)
        self.hospital_a = Hospital.objects.create(
            name="General Hospital A",
            registration_number="REG-HOSP-A",
            email="admin@hospa.com",
            phone="+12345678901",
            address="123 Health Ave",
            status=Hospital.Status.ACTIVE,
        )

        # Hospital B (Secondary Tenant for isolation testing)
        self.hospital_b = Hospital.objects.create(
            name="City Hospital B",
            registration_number="REG-HOSP-B",
            email="admin@hospb.com",
            phone="+12345678902",
            address="456 City Way",
            status=Hospital.Status.ACTIVE,
        )

        # Departments
        self.dept_clinic_a = Department.objects.create(
            hospital=self.hospital_a,
            name="OPD Clinic A",
            department_type=DepartmentType.CLINICAL,
        )
        self.dept_pharmacy_a = Department.objects.create(
            hospital=self.hospital_a,
            name="Central Pharmacy A",
            department_type=DepartmentType.PHARMACY,
        )
        self.dept_pharmacy_b = Department.objects.create(
            hospital=self.hospital_b,
            name="Central Pharmacy B",
            department_type=DepartmentType.PHARMACY,
        )

        # Users & Employees
        # Doctor A
        self.user_doc_a = User.objects.create_user(
            email="doc.a@hospa.com",
            password="Password123!",
            first_name="Gregory",
            last_name="House",
        )
        self.emp_doc_a = Employee.objects.create(
            user=self.user_doc_a,
            hospital=self.hospital_a,
            department=self.dept_clinic_a,
            employee_id="EMP-DOC-A",
            designation="Attending Physician",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        # Doctor Department and Specialization
        self.doc_dept_a = DoctorDepartment.objects.create(
            hospital=self.hospital_a,
            name="General Medicine",
        )
        self.doc_spec_a = DoctorSpecialization.objects.create(
            hospital=self.hospital_a,
            department=self.doc_dept_a,
            name="Internal Medicine",
        )

        self.doc_profile_a = Doctor.objects.create(
            employee=self.emp_doc_a,
            hospital=self.hospital_a,
            department=self.doc_dept_a,
            specialization=self.doc_spec_a,
            doctor_code="DOC-HOUSE-001",
            first_name="Gregory",
            last_name="House",
            gender=Doctor.Gender.MALE,
            phone="+12345678910",
            email="doc.a@hospa.com",
            registration_number="REG-DOC-A",
            consultation_fee=Decimal("150.00"),
        )

        # Pharmacist A
        self.user_pharm_a = User.objects.create_user(
            email="pharm.a@hospa.com",
            password="Password123!",
            first_name="Perry",
            last_name="Cox",
        )
        self.emp_pharm_a = Employee.objects.create(
            user=self.user_pharm_a,
            hospital=self.hospital_a,
            department=self.dept_pharmacy_a,
            employee_id="EMP-PHARM-A",
            designation="Chief Pharmacist",
            role=EmployeeRole.PHARMACIST,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # Receptionist A (should be denied dispensing access)
        self.user_recep_a = User.objects.create_user(
            email="recep.a@hospa.com",
            password="Password123!",
            first_name="Pam",
            last_name="Beesly",
        )
        self.emp_recep_a = Employee.objects.create(
            user=self.user_recep_a,
            hospital=self.hospital_a,
            department=self.dept_clinic_a,
            employee_id="EMP-RECEP-A",
            designation="Front Desk",
            role=EmployeeRole.RECEPTIONIST,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # Pharmacist B (Tenant B)
        self.user_pharm_b = User.objects.create_user(
            email="pharm.b@hospb.com",
            password="Password123!",
            first_name="Bob",
            last_name="Kelso",
        )
        self.emp_pharm_b = Employee.objects.create(
            user=self.user_pharm_b,
            hospital=self.hospital_b,
            department=self.dept_pharmacy_b,
            employee_id="EMP-PHARM-B",
            designation="Chief Pharmacist B",
            role=EmployeeRole.PHARMACIST,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # Patient in Hospital A
        self.patient_a = Patient.objects.create(
            hospital=self.hospital_a,
            first_name="John",
            last_name="Doe",
            date_of_birth="1985-05-15",
            gender=Patient.Gender.MALE,
            phone="+12345678999",
            email="john.doe@example.com",
        )

        # Patient Visit & Completed Consultation in Hospital A
        self.visit_a = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_date=timezone.now(),
            status=PatientVisit.Status.COMPLETED,
        )
        self.consultation_a = Consultation.objects.create(
            hospital=self.hospital_a,
            patient_visit=self.visit_a,
            doctor=self.doc_profile_a,
            complaints="Headache and fever",
            advice="Rest and take prescribed medicines",
        )

        # Pharmacy Setup in Hospital A
        self.category_a = MedicineCategory.objects.create(
            hospital=self.hospital_a,
            name="Antibiotics",
        )
        self.manufacturer_a = Manufacturer.objects.create(
            hospital=self.hospital_a,
            name="Pharma Corp",
        )
        self.supplier_a = Supplier.objects.create(
            hospital=self.hospital_a,
            name="Med Supply Co",
            phone="+12345678988",
        )

        # Medicines in Hospital A
        self.med_amox = Medicine.objects.create(
            hospital=self.hospital_a,
            category=self.category_a,
            manufacturer=self.manufacturer_a,
            medicine_code="MED-AMOX-500",
            name="Amoxicillin 500mg",
            generic_name="Amoxicillin",
            medicine_type=Medicine.MedicineType.CAPSULE,
            strength="500mg",
            purchase_price=Decimal("5.00"),
            selling_price=Decimal("12.50"),
            reorder_level=20,
            is_active=True,
        )
        self.med_para = Medicine.objects.create(
            hospital=self.hospital_a,
            category=self.category_a,
            manufacturer=self.manufacturer_a,
            medicine_code="MED-PARA-500",
            name="Paracetamol 500mg",
            generic_name="Paracetamol",
            medicine_type=Medicine.MedicineType.TABLET,
            strength="500mg",
            purchase_price=Decimal("1.00"),
            selling_price=Decimal("3.00"),
            reorder_level=50,
            is_active=True,
        )

        # Batches for Medicines in Hospital A
        self.batch_amox_1 = MedicineBatch.objects.create(
            hospital=self.hospital_a,
            medicine=self.med_amox,
            supplier=self.supplier_a,
            batch_number="BAT-AMOX-001",
            expiry_date=timezone.now().date() + datetime.timedelta(days=365),
            quantity_received=100,
            quantity_available=100,
            purchase_price=Decimal("5.00"),
            selling_price=Decimal("12.50"),
        )
        self.batch_para_1 = MedicineBatch.objects.create(
            hospital=self.hospital_a,
            medicine=self.med_para,
            supplier=self.supplier_a,
            batch_number="BAT-PARA-001",
            expiry_date=timezone.now().date() + datetime.timedelta(days=365),
            quantity_received=200,
            quantity_available=200,
            purchase_price=Decimal("1.00"),
            selling_price=Decimal("3.00"),
        )

        # Prescription in Clinic
        self.prescription_a = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=self.consultation_a,
            notes="Take with meals.",
        )
        self.p_item_amox = PrescriptionItem.objects.create(
            hospital=self.hospital_a,
            prescription=self.prescription_a,
            medicine_id=self.med_amox.id,
            dosage="500mg",
            frequency="TID",
            duration_days=7,
            quantity=21,
            instructions="After food",
        )
        self.p_item_para = PrescriptionItem.objects.create(
            hospital=self.hospital_a,
            prescription=self.prescription_a,
            medicine_id=self.med_para.id,
            dosage="500mg",
            frequency="PRN",
            duration_days=5,
            quantity=10,
            instructions="When fever occurs",
        )

    # ==========================================================================
    # 1. PRESCRIPTION RETRIEVAL BY PHARMACY
    # ==========================================================================

    def test_pharmacist_can_list_prescriptions_in_hospital(self):
        """Pharmacist can view prescriptions in their hospital with dispensing summary."""
        self.client.force_login(self.user_pharm_a)
        response = self.client.get(
            "/api/pharmacy/prescriptions/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data.get("results", response.data) if isinstance(response.data, dict) else response.data
        self.assertEqual(len(data), 1)
        item = data[0]
        self.assertEqual(item["id"], str(self.prescription_a.id))
        self.assertEqual(item["patient_name"], "John Doe")
        self.assertEqual(item["doctor_name"], "Dr. Gregory House")
        self.assertEqual(item["dispensing_summary"]["status"], "pending")
        self.assertEqual(len(item["items"]), 2)

    def test_pharmacist_can_get_dispensing_status(self):
        """Pharmacist can check real-time remaining quantities via dispensing-status endpoint."""
        self.client.force_login(self.user_pharm_a)
        response = self.client.get(
            f"/api/pharmacy/prescriptions/{self.prescription_a.id}/dispensing-status/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "pending")
        self.assertEqual(len(response.data["items"]), 2)
        # Verify item remaining quantities match prescribed
        amox_data = response.data["items_by_id"][str(self.p_item_amox.id)]
        self.assertEqual(amox_data["prescribed_quantity"], 21)
        self.assertEqual(amox_data["dispensed_quantity"], 0)
        self.assertEqual(amox_data["remaining_quantity"], 21)

    # ==========================================================================
    # 2. HOSPITAL TENANT ISOLATION
    # ==========================================================================

    def test_pharmacist_b_cannot_see_or_dispense_hospital_a_prescriptions(self):
        """Cross-tenant isolation: Pharmacist from Hospital B cannot view or dispense Hospital A prescription."""
        self.client.force_login(self.user_pharm_b)

        # Listing with Hospital B header returns empty
        response = self.client.get(
            "/api/pharmacy/prescriptions/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data.get("results", response.data) if isinstance(response.data, dict) else response.data
        self.assertEqual(len(data), 0)

        # Trying to access Hospital A directly with Hospital A header -> Forbidden
        response = self.client.get(
            f"/api/pharmacy/prescriptions/{self.prescription_a.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        # Trying to dispense Hospital A prescription under Hospital B context -> PermissionDenied
        payload = {
            "prescription_id": str(self.prescription_a.id),
            "items": [
                {
                    "prescription_item_id": str(self.p_item_amox.id),
                    "batch_id": str(self.batch_amox_1.id),
                    "quantity": 5,
                }
            ],
        }
        response = self.client.post(
            "/api/pharmacy/prescriptions/dispense/",
            payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    # ==========================================================================
    # 3. SUCCESSFUL FULL DISPENSING & STOCK DEDUCTION
    # ==========================================================================

    def test_successful_dispense_workflow(self):
        """Pharmacist dispenses full prescription. Verifies sale, items, and stock transactions."""
        self.client.force_login(self.user_pharm_a)

        payload = {
            "prescription_id": str(self.prescription_a.id),
            "items": [
                {
                    "prescription_item_id": str(self.p_item_amox.id),
                    "batch_id": str(self.batch_amox_1.id),
                    "quantity": 21,
                },
                {
                    "prescription_item_id": str(self.p_item_para.id),
                    "batch_id": str(self.batch_para_1.id),
                    "quantity": 10,
                },
            ],
            "discount": "5.00",
            "notes": "Dispensed to patient attendant.",
        }

        response = self.client.post(
            "/api/pharmacy/prescriptions/dispense/",
            payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        sale_data = response.data
        self.assertEqual(sale_data["status"], MedicineSale.Status.COMPLETED)
        self.assertEqual(len(sale_data["items"]), 2)

        # Check stock deduction
        self.batch_amox_1.refresh_from_db()
        self.batch_para_1.refresh_from_db()
        self.assertEqual(self.batch_amox_1.quantity_available, 100 - 21)  # 79
        self.assertEqual(self.batch_para_1.quantity_available, 200 - 10)  # 190

        # Check StockTransaction audit entries
        tx_amox = StockTransaction.objects.get(
            batch=self.batch_amox_1,
            reference_number=sale_data["sale_number"],
        )
        self.assertEqual(tx_amox.quantity_change, -21)
        self.assertEqual(tx_amox.transaction_type, StockTransaction.TransactionType.SALE)

        tx_para = StockTransaction.objects.get(
            batch=self.batch_para_1,
            reference_number=sale_data["sale_number"],
        )
        self.assertEqual(tx_para.quantity_change, -10)

        # Check updated prescription status
        summary = get_prescription_dispensing_summary(self.prescription_a)
        self.assertEqual(summary["status"], "fully_dispensed")

    # ==========================================================================
    # 4. PARTIAL DISPENSING
    # ==========================================================================

    def test_partial_dispensing_workflow(self):
        """Dispensing a fraction of prescribed items marks prescription as partially_dispensed."""
        self.client.force_login(self.user_pharm_a)

        # Dispense only 10 out of 21 Amoxicillin
        payload_1 = {
            "prescription_id": str(self.prescription_a.id),
            "items": [
                {
                    "prescription_item_id": str(self.p_item_amox.id),
                    "batch_id": str(self.batch_amox_1.id),
                    "quantity": 10,
                }
            ],
        }
        res_1 = self.client.post(
            "/api/pharmacy/prescriptions/dispense/",
            payload_1,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_1.status_code, status.HTTP_201_CREATED)

        summary_1 = get_prescription_dispensing_summary(self.prescription_a)
        self.assertEqual(summary_1["status"], "partially_dispensed")
        amox_sum_1 = summary_1["items_by_id"][str(self.p_item_amox.id)]
        self.assertEqual(amox_sum_1["dispensed_quantity"], 10)
        self.assertEqual(amox_sum_1["remaining_quantity"], 11)

        # Dispense remaining 11 Amoxicillin + 10 Paracetamol
        payload_2 = {
            "prescription_id": str(self.prescription_a.id),
            "items": [
                {
                    "prescription_item_id": str(self.p_item_amox.id),
                    "batch_id": str(self.batch_amox_1.id),
                    "quantity": 11,
                },
                {
                    "prescription_item_id": str(self.p_item_para.id),
                    "batch_id": str(self.batch_para_1.id),
                    "quantity": 10,
                },
            ],
        }
        res_2 = self.client.post(
            "/api/pharmacy/prescriptions/dispense/",
            payload_2,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_2.status_code, status.HTTP_201_CREATED)

        summary_2 = get_prescription_dispensing_summary(self.prescription_a)
        self.assertEqual(summary_2["status"], "fully_dispensed")

    # ==========================================================================
    # 5. DUPLICATE & OVER-DISPENSING PREVENTION
    # ==========================================================================

    def test_duplicate_dispensing_prevented(self):
        """Dispensing an already completed item returns a 400 validation error without deducting stock."""
        self.client.force_login(self.user_pharm_a)

        # 1. Full dispense
        payload = {
            "prescription_id": str(self.prescription_a.id),
            "items": [
                {
                    "prescription_item_id": str(self.p_item_amox.id),
                    "batch_id": str(self.batch_amox_1.id),
                    "quantity": 21,
                }
            ],
        }
        res_1 = self.client.post(
            "/api/pharmacy/prescriptions/dispense/",
            payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_1.status_code, status.HTTP_201_CREATED)
        self.batch_amox_1.refresh_from_db()
        self.assertEqual(self.batch_amox_1.quantity_available, 79)

        # 2. Attempt duplicate dispense for the same item
        res_2 = self.client.post(
            "/api/pharmacy/prescriptions/dispense/",
            payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already been fully dispensed", str(res_2.data))

        # Stock must remain unchanged
        self.batch_amox_1.refresh_from_db()
        self.assertEqual(self.batch_amox_1.quantity_available, 79)

    def test_over_dispensing_prevented(self):
        """Attempting to dispense more than prescribed returns 400 validation error."""
        self.client.force_login(self.user_pharm_a)

        payload = {
            "prescription_id": str(self.prescription_a.id),
            "items": [
                {
                    "prescription_item_id": str(self.p_item_amox.id),
                    "batch_id": str(self.batch_amox_1.id),
                    "quantity": 25,  # Prescribed is only 21
                }
            ],
        }
        response = self.client.post(
            "/api/pharmacy/prescriptions/dispense/",
            payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("exceeds remaining prescribed quantity", str(response.data))

        # Stock remains intact
        self.batch_amox_1.refresh_from_db()
        self.assertEqual(self.batch_amox_1.quantity_available, 100)

    # ==========================================================================
    # 6. INSUFFICIENT STOCK HANDLING & TRANSACTION ROLLBACK
    # ==========================================================================

    def test_insufficient_stock_fails_atomically(self):
        """If batch has insufficient stock, transaction aborts completely with no stock deduction."""
        self.client.force_login(self.user_pharm_a)

        # Set available stock lower than request
        self.batch_amox_1.quantity_available = 5
        self.batch_amox_1.save()

        payload = {
            "prescription_id": str(self.prescription_a.id),
            "items": [
                {
                    "prescription_item_id": str(self.p_item_para.id),
                    "batch_id": str(self.batch_para_1.id),
                    "quantity": 10,  # Valid
                },
                {
                    "prescription_item_id": str(self.p_item_amox.id),
                    "batch_id": str(self.batch_amox_1.id),
                    "quantity": 21,  # Insufficient stock (only 5 available)
                },
            ],
        }
        response = self.client.post(
            "/api/pharmacy/prescriptions/dispense/",
            payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Insufficient stock", str(response.data))

        # Check that neither batch was deducted
        self.batch_amox_1.refresh_from_db()
        self.batch_para_1.refresh_from_db()
        self.assertEqual(self.batch_amox_1.quantity_available, 5)
        self.assertEqual(self.batch_para_1.quantity_available, 200)

        # No sales or stock transactions created
        self.assertEqual(MedicineSale.objects.count(), 0)
        self.assertEqual(StockTransaction.objects.count(), 0)

    # ==========================================================================
    # 7. UNCOMPLETED CONSULTATION VALIDATION
    # ==========================================================================

    def test_cannot_dispense_for_uncompleted_consultation(self):
        """Prescriptions belonging to open/uncompleted consultations cannot be dispensed."""
        self.visit_a.status = PatientVisit.Status.IN_PROGRESS
        self.visit_a.save()

        self.client.force_login(self.user_pharm_a)
        payload = {
            "prescription_id": str(self.prescription_a.id),
            "items": [
                {
                    "prescription_item_id": str(self.p_item_amox.id),
                    "batch_id": str(self.batch_amox_1.id),
                    "quantity": 10,
                }
            ],
        }
        response = self.client.post(
            "/api/pharmacy/prescriptions/dispense/",
            payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Cannot dispense medicines for an uncompleted consultation", str(response.data))

    # ==========================================================================
    # 8. ROLE-BASED ACCESS CONTROL (RECEPTIONIST DENIAL)
    # ==========================================================================

    def test_receptionist_denied_dispensing_access(self):
        """Receptionists are strictly rejected from dispensing medicines."""
        self.client.force_login(self.user_recep_a)
        payload = {
            "prescription_id": str(self.prescription_a.id),
            "items": [
                {
                    "prescription_item_id": str(self.p_item_amox.id),
                    "batch_id": str(self.batch_amox_1.id),
                    "quantity": 10,
                }
            ],
        }
        response = self.client.post(
            "/api/pharmacy/prescriptions/dispense/",
            payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    # ==========================================================================
    # 9. COMPLETED CONSULTATION WITH IN_PROGRESS VISIT (PHASE 1)
    # ==========================================================================

    def test_pharmacy_visibility_and_dispense_for_completed_walkin_consultation_with_in_progress_visit(self):
        """
        A completed walk-in consultation (consultation.status == 'completed', appointment=None)
        with PatientVisit.status == IN_PROGRESS is visible in completed_only=true and can be dispensed.
        """
        walkin_visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-WALKIN-PHARM-001",
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        walkin_consultation = Consultation.objects.create(
            hospital=self.hospital_a,
            patient_visit=walkin_visit,
            doctor=self.doc_profile_a,
            appointment=None,
            complaints="Walk-in fever",
            advice="Take paracetamol",
            status=Consultation.Status.COMPLETED,
            completed_at=timezone.now(),
        )
        walkin_prescription = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=walkin_consultation,
            notes="Walk-in Rx",
        )
        walkin_item = PrescriptionItem.objects.create(
            hospital=self.hospital_a,
            prescription=walkin_prescription,
            medicine_id=self.med_para.id,
            dosage="500mg",
            frequency="PRN",
            duration_days=3,
            quantity=5,
            instructions="After meal",
        )

        self.client.force_login(self.user_pharm_a)

        list_res = self.client.get(
            "/api/pharmacy/prescriptions/?completed_only=true",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        results = list_res.data["results"] if isinstance(list_res.data, dict) and "results" in list_res.data else list_res.data
        returned_ids = {str(row["id"]) for row in results}
        self.assertIn(str(walkin_prescription.id), returned_ids)

        dispense_res = self.client.post(
            "/api/pharmacy/prescriptions/dispense/",
            {
                "prescription_id": str(walkin_prescription.id),
                "items": [
                    {
                        "prescription_item_id": str(walkin_item.id),
                        "batch_id": str(self.batch_para_1.id),
                        "quantity": 5,
                    }
                ],
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(dispense_res.status_code, status.HTTP_201_CREATED, dispense_res.data)
