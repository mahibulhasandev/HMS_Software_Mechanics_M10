import datetime
from decimal import Decimal
import uuid
from unittest.mock import patch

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

    def test_pharmacy_api_exposes_manual_medicine_details(self):
        manual_item = PrescriptionItem.objects.create(
            hospital=self.hospital_a,
            prescription=self.prescription_a,
            manual_medicine_name="Custom cough mixture",
            manual_medicine_details="Prepare as directed by doctor",
            dosage="5 ml", frequency="TID", duration_days=4, quantity=60,
        )
        self.client.force_login(self.user_pharm_a)
        response = self.client.get(
            "/api/pharmacy/prescriptions/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data.get("results", response.data) if isinstance(response.data, dict) else response.data
        item = next(i for i in data[0]["items"] if i["id"] == str(manual_item.id))
        self.assertEqual(item["medicine_name"], "Custom cough mixture")
        self.assertEqual(item["manual_medicine_details"], "Prepare as directed by doctor")
        self.assertIsNone(item["medicine_id"])

    def test_manual_medicine_cannot_be_dispensed_against_catalog_batch(self):
        manual_item = PrescriptionItem.objects.create(
            hospital=self.hospital_a,
            prescription=self.prescription_a,
            manual_medicine_name="Uncatalogued medicine",
            manual_medicine_details="Doctor supplied details",
            dosage="5 ml", frequency="TID", duration_days=4, quantity=12,
        )
        self.client.force_login(self.user_pharm_a)
        response = self.client.post(
            "/api/pharmacy/prescriptions/dispense/",
            {
                "prescription_id": str(self.prescription_a.id),
                "items": [{
                    "prescription_item_id": str(manual_item.id),
                    "batch_id": str(self.batch_amox_1.id),
                    "quantity": 2,
                }],
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("manual medicine", str(response.data).lower())
        self.batch_amox_1.refresh_from_db()
        self.assertEqual(self.batch_amox_1.quantity_available, 100)
        self.assertEqual(MedicineSale.objects.count(), 0)
        self.assertEqual(MedicineSaleItem.objects.count(), 0)
        self.assertEqual(StockTransaction.objects.count(), 0)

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

    def test_partial_dispensing_api_has_one_canonical_progress_location(self):
        self.client.force_login(self.user_pharm_a)
        response = self.client.post(
            "/api/pharmacy/prescriptions/dispense/",
            {
                "prescription_id": str(self.prescription_a.id),
                "items": [{
                    "prescription_item_id": str(self.p_item_amox.id),
                    "batch_id": str(self.batch_amox_1.id),
                    "quantity": 8,
                }],
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)

        queue_response = self.client.get(
            "/api/pharmacy/prescriptions/?completed_only=false&dispensing_status=partially_dispensed",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(queue_response.status_code, status.HTTP_200_OK)
        rows = queue_response.data.get("results", queue_response.data) if isinstance(queue_response.data, dict) else queue_response.data
        self.assertEqual(len(rows), 1)
        row = rows[0]
        progress = next(
            entry for entry in row["dispensing_summary"]["items"]
            if entry["prescription_item_id"] == str(self.p_item_amox.id)
        )
        self.assertEqual(progress["prescribed_quantity"], 21)
        self.assertEqual(progress["dispensed_quantity"], 8)
        self.assertEqual(progress["remaining_quantity"], 13)
        amox = next(entry for entry in row["items"] if entry["id"] == str(self.p_item_amox.id))
        self.assertEqual(amox["quantity"], 21)
        self.assertNotIn("remaining_quantity", amox)

    def test_prescription_queue_date_and_status_filters(self):
        today = timezone.localdate()
        old_date = today - datetime.timedelta(days=3)
        Prescription.objects.filter(pk=self.prescription_a.pk).update(
            prescribed_at=timezone.make_aware(datetime.datetime.combine(old_date, datetime.time.min))
        )
        empty_prescription = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=self.consultation_a,
            notes="No item prescription",
        )
        self.client.force_login(self.user_pharm_a)

        response = self.client.get(
            f"/api/pharmacy/prescriptions/?completed_only=false&dispensing_status=pending&date_from={today.isoformat()}",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = response.data.get("results", response.data) if isinstance(response.data, dict) else response.data
        self.assertEqual(rows, [])

        response = self.client.get(
            f"/api/pharmacy/prescriptions/?completed_only=false&dispensing_status=no_items&date_from={today.isoformat()}",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = response.data.get("results", response.data) if isinstance(response.data, dict) else response.data
        self.assertEqual([row["id"] for row in rows], [str(empty_prescription.id)])

        invalid_date = self.client.get(
            "/api/pharmacy/prescriptions/?date_from=not-a-date",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(invalid_date.status_code, status.HTTP_400_BAD_REQUEST)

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

    def test_empty_prescription_cannot_be_dispensed_through_service(self):
        from rest_framework.exceptions import ValidationError

        empty_prescription = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=self.consultation_a,
            notes="Diagnostic-only consultation",
        )
        self.consultation_a.status = Consultation.Status.COMPLETED
        self.consultation_a.save(update_fields=["status", "updated_at"])

        sales_before = MedicineSale.objects.count()
        stock_transactions_before = StockTransaction.objects.count()
        with self.assertRaises(ValidationError):
            dispense_prescription(
                prescription_id=empty_prescription.id,
                hospital_id=self.hospital_a.id,
                items_data=[],
            )

        self.assertEqual(MedicineSale.objects.count(), sales_before)
        self.assertEqual(StockTransaction.objects.count(), stock_transactions_before)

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

    def test_hospital_context_is_enforced_for_medicine_and_batch_creation(self):
        category_b = MedicineCategory.objects.create(hospital=self.hospital_b, name="Hospital B category")
        medicine_b = Medicine.objects.create(
            hospital=self.hospital_b,
            category=category_b,
            medicine_code="MED-B-001",
            name="Hospital B medicine",
        )
        self.client.force_login(self.user_pharm_a)

        medicine_count = Medicine.objects.count()
        medicine_response = self.client.post(
            "/api/pharmacy/medicines/",
            {
                "hospital": str(self.hospital_b.id),
                "category": str(category_b.id),
                "medicine_code": "SPOOF-B-001",
                "name": "Wrong tenant medicine",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(medicine_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Medicine.objects.count(), medicine_count)

        batch_count = MedicineBatch.objects.count()
        batch_response = self.client.post(
            "/api/pharmacy/batches/",
            {
                "hospital": str(self.hospital_b.id),
                "medicine": str(medicine_b.id),
                "batch_number": "SPOOF-B-BATCH",
                "expiry_date": (timezone.localdate() + datetime.timedelta(days=180)).isoformat(),
                "quantity_received": 10,
                "quantity_available": 10,
                "purchase_price": "1.00",
                "selling_price": "2.00",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(batch_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(MedicineBatch.objects.count(), batch_count)

        related_medicine_response = self.client.post(
            "/api/pharmacy/medicines/",
            {
                "hospital": str(self.hospital_a.id),
                "category": str(category_b.id),
                "medicine_code": "FOREIGN-CATEGORY",
                "name": "Wrong tenant category",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(related_medicine_response.status_code, status.HTTP_400_BAD_REQUEST)
        related_batch_response = self.client.post(
            "/api/pharmacy/batches/",
            {
                "hospital": str(self.hospital_a.id),
                "medicine": str(medicine_b.id),
                "batch_number": "FOREIGN-MEDICINE",
                "expiry_date": (timezone.localdate() + datetime.timedelta(days=180)).isoformat(),
                "quantity_received": 10,
                "quantity_available": 10,
                "purchase_price": "1.00",
                "selling_price": "2.00",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(related_batch_response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_pharmacy_dispensing_preserves_workflow_event(self):
        with patch("apps.workflow.integrations.on_pharmacy_dispensed") as event:
            sale = dispense_prescription(
                prescription_id=self.prescription_a.id,
                hospital_id=self.hospital_a.id,
                items_data=[{
                    "prescription_item_id": str(self.p_item_amox.id),
                    "batch_id": str(self.batch_amox_1.id),
                    "quantity": 5,
                }],
            )
        event.assert_called_once_with(sale, self.prescription_a, "partially_dispensed")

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


class PharmacyCatalogAndStockReceivingTests(TestCase):
    """Tests for MedicineCategory, Supplier, and Atomic Stock Receiving."""

    def setUp(self):
        self.client = APIClient()
        self.hosp_a = Hospital.objects.create(
            registration_number="HOSP-PHARM-A",
            name="Pharmacy Hospital A",
            address="Dhaka",
            phone="+8801710000001",
            email="pharma@a.org",
        )
        self.hosp_b = Hospital.objects.create(
            registration_number="HOSP-PHARM-B",
            name="Pharmacy Hospital B",
            address="Chattogram",
            phone="+8801710000002",
            email="pharmb@b.org",
        )
        self.pharm_user = User.objects.create_user(email="pharm.cat@a.org", password="Password123!")
        Employee.objects.create(
            user=self.pharm_user,
            hospital=self.hosp_a,
            employee_id="PHARM-CAT-1",
            designation="Pharmacist",
            role=EmployeeRole.PHARMACIST,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        self.admin_user = User.objects.create_user(email="admin.cat@a.org", password="Password123!")
        Employee.objects.create(
            user=self.admin_user,
            hospital=self.hosp_a,
            employee_id="ADM-CAT-1",
            designation="Hospital Admin",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        self.doc_user = User.objects.create_user(email="doc.cat@a.org", password="Password123!")
        Employee.objects.create(
            user=self.doc_user,
            hospital=self.hosp_a,
            employee_id="DOC-CAT-1",
            designation="Doctor",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        self.cat_a = MedicineCategory.objects.create(hospital=self.hosp_a, name="Antibiotics")
        self.cat_b = MedicineCategory.objects.create(hospital=self.hosp_b, name="Cardiology")
        self.sup_a = Supplier.objects.create(hospital=self.hosp_a, name="Square Pharma", phone="+8801700000011")
        self.sup_b = Supplier.objects.create(hospital=self.hosp_b, name="Beximco B", phone="+8801700000012")
        self.med_a = Medicine.objects.create(
            hospital=self.hosp_a,
            category=self.cat_a,
            medicine_code="MED-A1",
            name="Amoxicillin",
            selling_price="12.00",
        )
        self.med_b = Medicine.objects.create(
            hospital=self.hosp_b,
            category=self.cat_b,
            medicine_code="MED-B1",
            name="Atorvastatin",
            selling_price="20.00",
        )
        self.headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hosp_a.id)}
        self.headers_b = {"HTTP_X_HOSPITAL_ID": str(self.hosp_b.id)}

    def test_category_crud_permissions_and_tenant_isolation(self):
        # Anonymous -> 403
        self.assertEqual(
            self.client.get("/api/pharmacy/categories/", **self.headers_a).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        # Non-pharmacy role (Doctor) -> 403
        self.client.force_login(self.doc_user)
        self.assertEqual(
            self.client.get("/api/pharmacy/categories/", **self.headers_a).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        # Cross-hospital header for Hospital A pharmacist -> 403
        self.client.force_login(self.pharm_user)
        self.assertEqual(
            self.client.get("/api/pharmacy/categories/", **self.headers_b).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # List own hospital categories only
        res_list = self.client.get("/api/pharmacy/categories/", **self.headers_a)
        self.assertEqual(res_list.status_code, status.HTTP_200_OK)
        names = {row["name"] for row in res_list.data}
        self.assertEqual(names, {"Antibiotics"})

        # Create
        res_create = self.client.post(
            "/api/pharmacy/categories/",
            {"hospital": str(self.hosp_a.id), "name": "Analgesics", "description": "Pain relief"},
            format="json",
            **self.headers_a,
        )
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED, res_create.data)
        new_cat_id = res_create.data["id"]

        # Update
        res_patch = self.client.patch(
            f"/api/pharmacy/categories/{new_cat_id}/",
            {"description": "Updated pain relief"},
            format="json",
            **self.headers_a,
        )
        self.assertEqual(res_patch.status_code, status.HTTP_200_OK)

        # Pharmacist cannot delete catalog categories -> 403
        res_pharm_del = self.client.delete(f"/api/pharmacy/categories/{new_cat_id}/", **self.headers_a)
        self.assertEqual(res_pharm_del.status_code, status.HTTP_403_FORBIDDEN)

        # Hospital Admin can delete unreferenced category
        self.client.force_login(self.admin_user)
        res_del = self.client.delete(f"/api/pharmacy/categories/{new_cat_id}/", **self.headers_a)
        self.assertEqual(res_del.status_code, status.HTTP_204_NO_CONTENT)

        # Delete category referenced by Medicine returns 400 (ProtectedError handled cleanly)
        res_prot = self.client.delete(f"/api/pharmacy/categories/{self.cat_a.id}/", **self.headers_a)
        self.assertEqual(res_prot.status_code, status.HTTP_400_BAD_REQUEST)

        # Cannot access Hospital B category by ID
        self.assertEqual(
            self.client.get(f"/api/pharmacy/categories/{self.cat_b.id}/", **self.headers_a).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_supplier_crud_permissions_and_tenant_isolation(self):
        self.client.force_login(self.doc_user)
        self.assertEqual(
            self.client.get("/api/pharmacy/suppliers/", **self.headers_a).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.client.force_login(self.pharm_user)
        res_list = self.client.get("/api/pharmacy/suppliers/", **self.headers_a)
        self.assertEqual(res_list.status_code, status.HTTP_200_OK)
        self.assertEqual({row["name"] for row in res_list.data}, {"Square Pharma"})

        res_create = self.client.post(
            "/api/pharmacy/suppliers/",
            {"hospital": str(self.hosp_a.id), "name": "Incepta", "phone": "+8801700000022"},
            format="json",
            **self.headers_a,
        )
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED, res_create.data)
        sup_id = res_create.data["id"]

        res_patch = self.client.patch(
            f"/api/pharmacy/suppliers/{sup_id}/",
            {"contact_person": "Mr. Karim"},
            format="json",
            **self.headers_a,
        )
        self.assertEqual(res_patch.status_code, status.HTTP_200_OK)

        self.assertEqual(
            self.client.get(f"/api/pharmacy/suppliers/{self.sup_b.id}/", **self.headers_a).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_atomic_stock_receiving_creates_batch_and_single_purchase_ledger(self):
        self.client.force_login(self.pharm_user)
        payload = {
            "hospital": str(self.hosp_a.id),
            "medicine": str(self.med_a.id),
            "supplier": str(self.sup_a.id),
            "batch_number": "AMX-RCV-01",
            "manufacturing_date": "2026-01-01",
            "expiry_date": "2028-01-01",
            "quantity_received": 50,
            "quantity_available": 50,
            "purchase_price": "8.00",
            "selling_price": "12.00",
        }
        res = self.client.post("/api/pharmacy/batches/", payload, format="json", **self.headers_a)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)

        batch = MedicineBatch.objects.get(hospital=self.hosp_a, batch_number="AMX-RCV-01")
        txs = StockTransaction.objects.filter(hospital=self.hosp_a, batch=batch)
        self.assertEqual(txs.count(), 1)
        tx = txs.first()
        self.assertEqual(tx.transaction_type, StockTransaction.TransactionType.PURCHASE)
        self.assertEqual(tx.quantity_change, 50)

        # Direct stock tampering via PATCH is rejected
        tamper = self.client.patch(
            f"/api/pharmacy/batches/{batch.id}/",
            {"quantity_available": 999},
            format="json",
            **self.headers_a,
        )
        self.assertEqual(tamper.status_code, status.HTTP_400_BAD_REQUEST)
        batch.refresh_from_db()
        self.assertEqual(batch.quantity_available, 50)

    def test_stock_receiving_validations_and_rollback_on_ledger_failure(self):
        from unittest.mock import patch

        self.client.force_login(self.pharm_user)
        base_payload = {
            "hospital": str(self.hosp_a.id),
            "medicine": str(self.med_a.id),
            "supplier": str(self.sup_a.id),
            "batch_number": "AMX-VAL-01",
            "expiry_date": "2028-01-01",
            "quantity_received": 25,
            "quantity_available": 25,
            "purchase_price": "8.00",
            "selling_price": "12.00",
        }

        # Cross-hospital medicine -> 400
        bad_med = {**base_payload, "medicine": str(self.med_b.id)}
        self.assertEqual(
            self.client.post("/api/pharmacy/batches/", bad_med, format="json", **self.headers_a).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Cross-hospital supplier -> 400
        bad_sup = {**base_payload, "supplier": str(self.sup_b.id)}
        self.assertEqual(
            self.client.post("/api/pharmacy/batches/", bad_sup, format="json", **self.headers_a).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Invalid quantity (0) -> 400
        bad_qty = {**base_payload, "quantity_received": 0, "quantity_available": 0}
        self.assertEqual(
            self.client.post("/api/pharmacy/batches/", bad_qty, format="json", **self.headers_a).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Rollback: if StockTransaction.objects.create fails, MedicineBatch must NOT persist
        before_batches = MedicineBatch.objects.count()
        before_txs = StockTransaction.objects.count()
        with patch("apps.pharmacy.services.StockTransaction.objects.create", side_effect=RuntimeError("Ledger failure")):
            with self.assertRaises(RuntimeError):
                self.client.post("/api/pharmacy/batches/", base_payload, format="json", **self.headers_a)
        self.assertEqual(MedicineBatch.objects.count(), before_batches)
        self.assertEqual(StockTransaction.objects.count(), before_txs)

    def test_l1_batch_delete_disabled_and_medicine_protected_error_handled(self):
        self.client.force_login(self.pharm_user)
        batch = MedicineBatch.objects.create(
            hospital=self.hosp_a,
            medicine=self.med_a,
            supplier=self.sup_a,
            batch_number="L1-NODEL-BATCH",
            expiry_date="2028-01-01",
            quantity_received=10,
            quantity_available=10,
            purchase_price="5.00",
            selling_price="8.00",
        )
        StockTransaction.objects.create(
            hospital=self.hosp_a,
            batch=batch,
            transaction_type=StockTransaction.TransactionType.PURCHASE,
            quantity_change=10,
            reference_number="L1-CHECK",
            notes="L1 ledger check",
        )

        # Hard DELETE on MedicineBatch returns 405 and keeps batch + ledger intact
        res_batch_del = self.client.delete(f"/api/pharmacy/batches/{batch.id}/", **self.headers_a)
        self.assertEqual(res_batch_del.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertTrue(MedicineBatch.objects.filter(id=batch.id).exists())
        self.assertTrue(StockTransaction.objects.filter(batch=batch).exists())

        # Pharmacist cannot delete Medicine -> 403
        res_pharm_med_del = self.client.delete(f"/api/pharmacy/medicines/{self.med_a.id}/", **self.headers_a)
        self.assertEqual(res_pharm_med_del.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(Medicine.objects.filter(id=self.med_a.id).exists())

        # Hospital Admin DELETE on Medicine referenced by MedicineBatch returns 400 (ProtectedError handled)
        self.client.force_login(self.admin_user)
        res_med_del = self.client.delete(f"/api/pharmacy/medicines/{self.med_a.id}/", **self.headers_a)
        self.assertEqual(res_med_del.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(Medicine.objects.filter(id=self.med_a.id).exists())

    def test_l3_3_dispense_aggregates_duplicate_batch_and_rolls_back(self):
        from apps.clinic.models import Consultation, Prescription, PrescriptionItem
        from apps.doctors.models import Doctor, DoctorDepartment
        from apps.patients.models import Patient, PatientVisit
        from apps.pharmacy.services import dispense_prescription
        from rest_framework.exceptions import ValidationError as DRFValidationError

        patient = Patient.objects.create(
            hospital=self.hosp_a,
            patient_number="PAT-L33-PHARM",
            first_name="Pharm",
            last_name="Patient",
            phone="+8801700999888",
            gender=Patient.Gender.MALE,
        )
        visit = PatientVisit.objects.create(
            hospital=self.hosp_a,
            patient=patient,
            visit_number="VIS-L33-PHARM",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        ddept = DoctorDepartment.objects.create(hospital=self.hosp_a, name="L33 Med Dept")
        doc = Doctor.objects.create(
            hospital=self.hosp_a,
            department=ddept,
            first_name="Dr",
            last_name="Pharm",
            registration_number="BMDC-L33-PH",
            status=Doctor.Status.ACTIVE,
        )
        cons = Consultation.objects.create(
            hospital=self.hosp_a,
            doctor=doc,
            patient_visit=visit,
            status=Consultation.Status.COMPLETED,
            completed_at=timezone.now(),
        )
        rx = Prescription.objects.create(hospital=self.hosp_a, consultation=cons)
        p_item_1 = PrescriptionItem.objects.create(
            hospital=self.hosp_a,
            prescription=rx,
            medicine_id=self.med_a.id,
            dosage="500mg",
            frequency="1-0-1",
            duration_days=3,
            quantity=6,
        )
        p_item_2 = PrescriptionItem.objects.create(
            hospital=self.hosp_a,
            prescription=rx,
            medicine_id=self.med_a.id,
            dosage="500mg",
            frequency="1-0-1",
            duration_days=3,
            quantity=6,
        )
        batch = MedicineBatch.objects.create(
            hospital=self.hosp_a,
            medicine=self.med_a,
            supplier=self.sup_a,
            batch_number="L33-AGG-BATCH",
            expiry_date="2028-06-01",
            quantity_received=10,
            quantity_available=10,
            purchase_price="5.00",
            selling_price="8.00",
        )

        # 1. Duplicate batch_id summing to 12 > available 10 raises ValidationError (never IntegrityError)
        with self.assertRaises(DRFValidationError):
            dispense_prescription(
                hospital_id=self.hosp_a.id,
                prescription_id=rx.id,
                items_data=[
                    {"prescription_item_id": str(p_item_1.id), "batch_id": str(batch.id), "quantity": 6},
                    {"prescription_item_id": str(p_item_2.id), "batch_id": str(batch.id), "quantity": 6},
                ],
            )
        batch.refresh_from_db()
        self.assertEqual(batch.quantity_available, 10)
        self.assertEqual(MedicineSale.objects.filter(prescription=rx).count(), 0)

        # 2. Simulated StockTransaction.objects.create failure rolls back MedicineSale + batch deduction
        with patch("apps.pharmacy.services.StockTransaction.objects.create", side_effect=RuntimeError("Stock ledger error")):
            with self.assertRaises(RuntimeError):
                dispense_prescription(
                    hospital_id=self.hosp_a.id,
                    prescription_id=rx.id,
                    items_data=[
                        {"prescription_item_id": str(p_item_1.id), "batch_id": str(batch.id), "quantity": 4},
                    ],
                )
        batch.refresh_from_db()
        self.assertEqual(batch.quantity_available, 10)
        self.assertEqual(MedicineSale.objects.filter(prescription=rx).count(), 0)
        self.assertEqual(StockTransaction.objects.filter(batch=batch).count(), 0)

    def test_l3_5_medicine_cross_hospital_update_blocked(self):
        from apps.pharmacy.models import Manufacturer

        mfr_a = Manufacturer.objects.create(hospital=self.hosp_a, name="Mfr A")
        mfr_b = Manufacturer.objects.create(hospital=self.hosp_b, name="Mfr B")
        self.med_a.manufacturer = mfr_a
        self.med_a.save(update_fields=["manufacturer"])

        self.client.force_authenticate(user=self.pharm_user)

        # 1. Attempt to move medicine to Hospital B via PATCH
        res_hosp = self.client.patch(
            f"/api/pharmacy/medicines/{self.med_a.id}/",
            {"hospital": str(self.hosp_b.id)},
            format="json",
            **self.headers_a,
        )
        self.assertEqual(res_hosp.status_code, status.HTTP_400_BAD_REQUEST, res_hosp.data)
        self.med_a.refresh_from_db()
        self.assertEqual(self.med_a.hospital_id, self.hosp_a.id)

        # 2. Attempt to assign Hospital B category via PATCH
        res_cat = self.client.patch(
            f"/api/pharmacy/medicines/{self.med_a.id}/",
            {"category": str(self.cat_b.id)},
            format="json",
            **self.headers_a,
        )
        self.assertEqual(res_cat.status_code, status.HTTP_400_BAD_REQUEST, res_cat.data)
        self.med_a.refresh_from_db()
        self.assertEqual(self.med_a.category_id, self.cat_a.id)

        # 3. Attempt to assign Hospital B manufacturer via PATCH
        res_mfr = self.client.patch(
            f"/api/pharmacy/medicines/{self.med_a.id}/",
            {"manufacturer": str(mfr_b.id)},
            format="json",
            **self.headers_a,
        )
        self.assertEqual(res_mfr.status_code, status.HTTP_400_BAD_REQUEST, res_mfr.data)
        self.med_a.refresh_from_db()
        self.assertEqual(self.med_a.manufacturer_id, mfr_a.id)

        # 4. Same-hospital legitimate PATCH still succeeds
        res_ok = self.client.patch(
            f"/api/pharmacy/medicines/{self.med_a.id}/",
            {"selling_price": "15.00"},
            format="json",
            **self.headers_a,
        )
        self.assertEqual(res_ok.status_code, status.HTTP_200_OK, res_ok.data)
        self.med_a.refresh_from_db()
        self.assertEqual(str(self.med_a.selling_price), "15.00")

    def test_l3_7_dispense_validates_optional_invoice_ownership_and_status(self):
        import uuid
        from decimal import Decimal
        from django.db import transaction
        from django.utils import timezone
        from apps.accounting.models import Invoice, InvoiceStatus
        from apps.accounting.rls import accounting_rls_context
        from apps.clinic.models import Consultation, Prescription, PrescriptionItem
        from apps.doctors.models import Doctor, DoctorDepartment
        from apps.patients.models import Patient, PatientVisit

        pat_a = Patient.objects.create(
            hospital=self.hosp_a,
            patient_number="L37-PAT-A",
            first_name="Inv",
            last_name="Check",
            gender="male",
            phone="+8801700007701",
        )
        other_pat_a = Patient.objects.create(
            hospital=self.hosp_a,
            patient_number="L37-PAT-A2",
            first_name="Other",
            last_name="Patient",
            gender="female",
            phone="+8801700007702",
        )
        dept_a = DoctorDepartment.objects.create(hospital=self.hosp_a, name="L37 Pharm Dept")
        doc_a = Doctor.objects.create(
            hospital=self.hosp_a,
            department=dept_a,
            doctor_code="DOC-L37-PH",
            first_name="Pharm",
            last_name="Doc",
            phone="+8801700007703",
            consultation_fee=Decimal("400.00"),
        )
        visit_a = PatientVisit.objects.create(
            hospital=self.hosp_a,
            patient=pat_a,
            visit_number="VIS-L37-PH-1",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        other_visit_a = PatientVisit.objects.create(
            hospital=self.hosp_a,
            patient=pat_a,
            visit_number="VIS-L37-PH-2",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        cons = Consultation.objects.create(
            hospital=self.hosp_a,
            patient_visit=visit_a,
            doctor=doc_a,
            status=Consultation.Status.COMPLETED,
        )
        rx = Prescription.objects.create(hospital=self.hosp_a, consultation=cons)
        p_item = PrescriptionItem.objects.create(
            hospital=self.hosp_a,
            prescription=rx,
            medicine_id=self.med_a.id,
            dosage="500mg",
            frequency="1-0-1",
            duration_days=2,
            quantity=4,
        )
        batch = MedicineBatch.objects.create(
            hospital=self.hosp_a,
            medicine=self.med_a,
            supplier=self.sup_a,
            batch_number="L37-INV-BATCH",
            expiry_date="2028-12-01",
            quantity_received=10,
            quantity_available=10,
            purchase_price="5.00",
            selling_price="12.00",
        )

        with transaction.atomic():
            with accounting_rls_context(self.hosp_b.id):
                inv_b = Invoice.objects.create(
                    hospital_id=self.hosp_b.id,
                    invoice_number=f"INV-L37-B-{uuid.uuid4().hex[:5]}",
                    subtotal=Decimal("0.00"),
                    discount=Decimal("0.00"),
                    total=Decimal("0.00"),
                    amount_paid=Decimal("0.00"),
                    status=InvoiceStatus.DRAFT,
                    issued_at=timezone.now(),
                    created_by_hospital_user_id=uuid.uuid4(),
                )
        with transaction.atomic():
            with accounting_rls_context(self.hosp_a.id):
                inv_void = Invoice.objects.create(
                    hospital_id=self.hosp_a.id,
                    patient_id=pat_a.id,
                    patient_visit_id=visit_a.id,
                    invoice_number=f"INV-L37-VOID-{uuid.uuid4().hex[:5]}",
                    subtotal=Decimal("0.00"),
                    discount=Decimal("0.00"),
                    total=Decimal("0.00"),
                    amount_paid=Decimal("0.00"),
                    status=InvoiceStatus.VOIDED,
                    issued_at=timezone.now(),
                    created_by_hospital_user_id=uuid.uuid4(),
                )
                inv_wrong_pat = Invoice.objects.create(
                    hospital_id=self.hosp_a.id,
                    patient_id=other_pat_a.id,
                    invoice_number=f"INV-L37-WP-{uuid.uuid4().hex[:5]}",
                    subtotal=Decimal("0.00"),
                    discount=Decimal("0.00"),
                    total=Decimal("0.00"),
                    amount_paid=Decimal("0.00"),
                    status=InvoiceStatus.DRAFT,
                    issued_at=timezone.now(),
                    created_by_hospital_user_id=uuid.uuid4(),
                )
                inv_wrong_visit = Invoice.objects.create(
                    hospital_id=self.hosp_a.id,
                    patient_id=pat_a.id,
                    patient_visit_id=other_visit_a.id,
                    invoice_number=f"INV-L37-WV-{uuid.uuid4().hex[:5]}",
                    subtotal=Decimal("0.00"),
                    discount=Decimal("0.00"),
                    total=Decimal("0.00"),
                    amount_paid=Decimal("0.00"),
                    status=InvoiceStatus.DRAFT,
                    issued_at=timezone.now(),
                    created_by_hospital_user_id=uuid.uuid4(),
                )
                inv_valid = Invoice.objects.create(
                    hospital_id=self.hosp_a.id,
                    patient_id=pat_a.id,
                    patient_visit_id=visit_a.id,
                    invoice_number=f"INV-L37-OK-{uuid.uuid4().hex[:5]}",
                    subtotal=Decimal("0.00"),
                    discount=Decimal("0.00"),
                    total=Decimal("0.00"),
                    amount_paid=Decimal("0.00"),
                    status=InvoiceStatus.DRAFT,
                    issued_at=timezone.now(),
                    created_by_hospital_user_id=uuid.uuid4(),
                )

        self.client.force_authenticate(user=self.pharm_user)
        base_payload = {
            "prescription_id": str(rx.id),
            "items": [{"prescription_item_id": str(p_item.id), "batch_id": str(batch.id), "quantity": 2}],
        }
        for bad_inv_id in (inv_b.id, uuid.uuid4(), inv_void.id, inv_wrong_pat.id, inv_wrong_visit.id):
            res = self.client.post(
                "/api/pharmacy/prescriptions/dispense/",
                {**base_payload, "invoice_id": str(bad_inv_id)},
                format="json",
                **self.headers_a,
            )
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, (bad_inv_id, res.data))
            self.assertIn("invoice_id", res.data)

        batch.refresh_from_db()
        self.assertEqual(batch.quantity_available, 10)
        self.assertEqual(StockTransaction.objects.filter(batch=batch).count(), 0)

        # Valid same-hospital/patient/visit invoice succeeds and deducts stock atomically
        ok_res = self.client.post(
            "/api/pharmacy/prescriptions/dispense/",
            {**base_payload, "invoice_id": str(inv_valid.id)},
            format="json",
            **self.headers_a,
        )
        self.assertEqual(ok_res.status_code, status.HTTP_201_CREATED, ok_res.data)
        self.assertEqual(ok_res.data["invoice_id"], str(inv_valid.id))
        batch.refresh_from_db()
        self.assertEqual(batch.quantity_available, 8)
        self.assertEqual(StockTransaction.objects.filter(batch=batch).count(), 1)

    def test_l3_9_doctor_prescribing_catalog_read_only_and_isolated(self):
        inactive_med = Medicine.objects.create(
            hospital=self.hosp_a,
            category=self.cat_a,
            medicine_code="MED-A-INACTIVE",
            name="Hidden Inactive Med",
            selling_price="5.00",
            is_active=False,
        )
        acct_user = User.objects.create_user(email="acct.rx.cat@a.org", password="Password123!")
        Employee.objects.create(
            user=acct_user,
            hospital=self.hosp_a,
            employee_id="ACCT-RX-CAT-1",
            designation="Accountant",
            role=EmployeeRole.ACCOUNTANT,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        rec_user = User.objects.create_user(email="rec.rx.cat@a.org", password="Password123!")
        Employee.objects.create(
            user=rec_user,
            hospital=self.hosp_a,
            employee_id="REC-RX-CAT-1",
            designation="Receptionist",
            role=EmployeeRole.RECEPTIONIST,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # 1. Unauthenticated rejected (403)
        self.client.force_authenticate(user=None)
        self.assertEqual(
            self.client.get("/api/pharmacy/prescribing-catalog/", **self.headers_a).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # 2. Doctor reads same-hospital active medicines ONLY with minimal prescribing fields
        self.client.force_authenticate(user=self.doc_user)
        doc_res = self.client.get("/api/pharmacy/prescribing-catalog/", **self.headers_a)
        self.assertEqual(doc_res.status_code, status.HTTP_200_OK, doc_res.data)
        rows = doc_res.data.get("results") if isinstance(doc_res.data, dict) else doc_res.data
        returned_ids = [r["id"] for r in rows]
        self.assertIn(str(self.med_a.id), returned_ids)
        self.assertNotIn(str(self.med_b.id), returned_ids)
        self.assertNotIn(str(inactive_med.id), returned_ids)
        sample = next(r for r in rows if r["id"] == str(self.med_a.id))
        for hidden_field in ("purchase_price", "selling_price", "batches", "total_stock", "reorder_level"):
            self.assertNotIn(hidden_field, sample)

        # 3. Doctor cannot read Hospital B catalog
        cross_res = self.client.get("/api/pharmacy/prescribing-catalog/", **self.headers_b)
        self.assertEqual(cross_res.status_code, status.HTTP_403_FORBIDDEN)

        # 4. Doctor cannot mutate prescribing-catalog or access full /medicines/ endpoint
        for method_call in (
            lambda: self.client.post("/api/pharmacy/prescribing-catalog/", {"name": "X"}, format="json", **self.headers_a),
            lambda: self.client.patch(f"/api/pharmacy/prescribing-catalog/{self.med_a.id}/", {"name": "X"}, format="json", **self.headers_a),
            lambda: self.client.delete(f"/api/pharmacy/prescribing-catalog/{self.med_a.id}/", **self.headers_a),
            lambda: self.client.get("/api/pharmacy/medicines/", **self.headers_a),
        ):
            self.assertEqual(method_call().status_code, status.HTTP_403_FORBIDDEN)

        # 5. Pharmacist keeps full access to both prescribing-catalog and /medicines/
        self.client.force_authenticate(user=self.pharm_user)
        self.assertEqual(
            self.client.get("/api/pharmacy/prescribing-catalog/", **self.headers_a).status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.get("/api/pharmacy/medicines/", **self.headers_a).status_code,
            status.HTTP_200_OK,
        )

        # 6. Accountant & Receptionist are denied prescribing-catalog (403)
        for denied_user in (acct_user, rec_user):
            self.client.force_authenticate(user=denied_user)
            self.assertEqual(
                self.client.get("/api/pharmacy/prescribing-catalog/", **self.headers_a).status_code,
                status.HTTP_403_FORBIDDEN,
            )

    def test_p0_2_medicine_delete_blocked_by_prescription_item_and_admin_only(self):
        """P0.2: Pharmacists cannot delete catalog items; Admin cannot delete medicine in prescriptions."""
        from apps.clinic.models import Consultation, Prescription, PrescriptionItem
        from apps.doctors.models import Doctor, DoctorDepartment
        from apps.patients.models import Patient, PatientVisit

        rx_med = Medicine.objects.create(
            hospital=self.hosp_a,
            category=self.cat_a,
            medicine_code="MED-P02-RX",
            name="Prescribed Only Med",
            generic_name="POM",
            strength="100mg",
            selling_price="10.00",
        )
        free_med = Medicine.objects.create(
            hospital=self.hosp_a,
            category=self.cat_a,
            medicine_code="MED-P02-FREE",
            name="Free Unreferenced Med",
            generic_name="FUM",
            strength="100mg",
            selling_price="10.00",
        )
        sup_free = Supplier.objects.create(
            hospital=self.hosp_a,
            name="Free Supplier P02",
            phone="+8801700009999",
        )

        patient = Patient.objects.create(
            hospital=self.hosp_a,
            patient_number="PAT-P02-RX",
            first_name="Rx",
            last_name="Patient",
            phone="+8801700009998",
            gender=Patient.Gender.MALE,
        )
        visit = PatientVisit.objects.create(
            hospital=self.hosp_a,
            patient=patient,
            visit_number="VIS-P02-RX",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        dd = DoctorDepartment.objects.create(hospital=self.hosp_a, name="P02 Pharm Dept")
        doc = Doctor.objects.create(
            hospital=self.hosp_a,
            department=dd,
            doctor_code="DOC-P02-RX",
            first_name="Rx",
            last_name="Doc",
            phone="+8801700009997",
        )
        cons = Consultation.objects.create(hospital=self.hosp_a, patient_visit=visit, doctor=doc)
        rx = Prescription.objects.create(hospital=self.hosp_a, consultation=cons)
        PrescriptionItem.objects.create(
            hospital=self.hosp_a,
            prescription=rx,
            medicine_id=rx_med.id,
            dosage="1 tab",
            frequency="BD",
            duration_days=5,
            quantity=10,
        )

        # Pharmacist denied DELETE on medicine, category, and supplier
        self.client.force_login(self.pharm_user)
        for path in (
            f"/api/pharmacy/medicines/{free_med.id}/",
            f"/api/pharmacy/categories/{self.cat_a.id}/",
            f"/api/pharmacy/suppliers/{sup_free.id}/",
        ):
            self.assertEqual(
                self.client.delete(path, **self.headers_a).status_code,
                status.HTTP_403_FORBIDDEN,
                path,
            )

        # Admin blocked when medicine is referenced by PrescriptionItem
        self.client.force_login(self.admin_user)
        blocked = self.client.delete(f"/api/pharmacy/medicines/{rx_med.id}/", **self.headers_a)
        self.assertEqual(blocked.status_code, status.HTTP_400_BAD_REQUEST, blocked.data)
        self.assertIn("is_active=False", str(blocked.data))
        self.assertTrue(Medicine.objects.filter(id=rx_med.id).exists())

        # Admin can delete unreferenced medicine & supplier
        self.assertEqual(
            self.client.delete(f"/api/pharmacy/medicines/{free_med.id}/", **self.headers_a).status_code,
            status.HTTP_204_NO_CONTENT,
        )
        self.assertEqual(
            self.client.delete(f"/api/pharmacy/suppliers/{sup_free.id}/", **self.headers_a).status_code,
            status.HTTP_204_NO_CONTENT,
        )

    def test_p0_3_purchase_and_sale_items_protected_from_parent_delete(self):
        """P0.3: Deleting a Purchase or MedicineSale with child items raises ProtectedError."""
        from django.db.models import ProtectedError
        from apps.pharmacy.models import Purchase, PurchaseItem

        purchase = Purchase.objects.create(
            hospital=self.hosp_a,
            supplier=self.sup_a,
            purchase_number="PUR-P03-PROT",
            purchase_date=timezone.localdate(),
            total_amount=Decimal("100.00"),
        )
        PurchaseItem.objects.create(
            hospital=self.hosp_a,
            purchase=purchase,
            medicine=self.med_a,
            batch_number="PUR-B-P03",
            expiry_date=timezone.localdate() + timezone.timedelta(days=365),
            quantity=10,
            unit_price=Decimal("10.00"),
            total_price=Decimal("100.00"),
        )
        with self.assertRaises(ProtectedError):
            purchase.delete()

        batch = MedicineBatch.objects.create(
            hospital=self.hosp_a,
            medicine=self.med_a,
            supplier=self.sup_a,
            batch_number="SALE-B-P03",
            expiry_date=timezone.localdate() + timezone.timedelta(days=365),
            quantity_received=10,
            quantity_available=10,
            purchase_price=Decimal("10.00"),
            selling_price=Decimal("15.00"),
        )
        sale = MedicineSale.objects.create(
            hospital=self.hosp_a,
            sale_number="SALE-P03-PROT",
            sale_date=timezone.now(),
            subtotal=Decimal("15.00"),
            discount=Decimal("0.00"),
            total_amount=Decimal("15.00"),
        )
        MedicineSaleItem.objects.create(
            hospital=self.hosp_a,
            sale=sale,
            batch=batch,
            quantity=1,
            unit_price=Decimal("15.00"),
            total_price=Decimal("15.00"),
        )
        with self.assertRaises(ProtectedError):
            sale.delete()
