import datetime
import uuid
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.hospitals.models import Hospital
from apps.core.models import (
    Employee,
    EmployeeRole,
    EmploymentStatus,
    ApprovalStatus,
)
from apps.doctors.models import Doctor, DoctorDepartment
from apps.patients.models import Patient, PatientVisit
from apps.clinic.models import (
    Appointment,
    Consultation,
    Diagnosis,
    Prescription,
    PrescriptionItem,
)
from apps.pharmacy.models import Medicine, MedicineCategory, Manufacturer

User = get_user_model()


class PrescriptionAndItemAPITests(TestCase):
    """
    Test Suite for Clinic Prescription & PrescriptionItem Management:
    1. Doctor creates prescription for their assigned consultation.
    2. Patient & doctor details derived through consultation (no duplication).
    3. Doctor adds prescription items with dosage, frequency, duration, quantity, instructions.
    4. Integration with Pharmacy Medicine (validates medicine_id, rejects inactive or foreign medicines).
    5. Receptionist access rejection (403 Forbidden).
    6. Nurse and Pharmacist view-only access.
    7. Doctor ownership enforcement (Doctor A cannot prescribe or edit Doctor B's consultation).
    8. Cross-hospital isolation (Hospital B doctor cannot access Hospital A prescriptions).
    9. Re-parenting prevention (cannot change consultation or hospital on update).
    10. Completed consultation restrictions (cannot add, update, or delete prescriptions/items).
    11. Field-level validation (duration >= 1, quantity >= 1, non-blank dosage/frequency).
    12. Query param filtering (by consultation_id and patient_id).
    """

    @classmethod
    def setUpTestData(cls):
        # 1. Hospitals
        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-RX-A",
            name="Prescription Hospital Alpha",
            address="Dhaka",
            phone="01711111188",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-RX-B",
            name="Prescription Hospital Beta",
            address="Chittagong",
            phone="01722222288",
        )

        # 2. Users and Employees in Hospital A
        # Admin
        cls.user_admin = User.objects.create_user(
            email="admin.rx@example.com",
            password="AdminPassword123!",
        )
        cls.emp_admin = Employee.objects.create(
            user=cls.user_admin,
            hospital=cls.hospital_a,
            employee_id="ADM-RX-01",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # Doctor 1 (prescribing doctor)
        cls.user_doc1 = User.objects.create_user(
            email="doc1.rx@example.com",
            password="Doc1Password123!",
        )
        cls.emp_doc1 = Employee.objects.create(
            user=cls.user_doc1,
            hospital=cls.hospital_a,
            employee_id="DOC-RX-01",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # Doctor 2 (peer doctor)
        cls.user_doc2 = User.objects.create_user(
            email="doc2.rx@example.com",
            password="Doc2Password123!",
        )
        cls.emp_doc2 = Employee.objects.create(
            user=cls.user_doc2,
            hospital=cls.hospital_a,
            employee_id="DOC-RX-02",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # Nurse
        cls.user_nurse = User.objects.create_user(
            email="nurse.rx@example.com",
            password="NursePassword123!",
        )
        cls.emp_nurse = Employee.objects.create(
            user=cls.user_nurse,
            hospital=cls.hospital_a,
            employee_id="NUR-RX-01",
            role=EmployeeRole.NURSE,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # Pharmacist
        cls.user_pharmacist = User.objects.create_user(
            email="pharm.rx@example.com",
            password="PharmPassword123!",
        )
        cls.emp_pharmacist = Employee.objects.create(
            user=cls.user_pharmacist,
            hospital=cls.hospital_a,
            employee_id="PHM-RX-01",
            role=EmployeeRole.PHARMACIST,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # Receptionist
        cls.user_receptionist = User.objects.create_user(
            email="rec.rx@example.com",
            password="RecPassword123!",
        )
        cls.emp_receptionist = Employee.objects.create(
            user=cls.user_receptionist,
            hospital=cls.hospital_a,
            employee_id="REC-RX-01",
            role=EmployeeRole.RECEPTIONIST,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # Doctor in Hospital B (cross-tenant)
        cls.user_doc_b = User.objects.create_user(
            email="doc.b.rx@example.com",
            password="DocBPassword123!",
        )
        cls.emp_doc_b = Employee.objects.create(
            user=cls.user_doc_b,
            hospital=cls.hospital_b,
            employee_id="DOC-RX-B01",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # 3. Doctor profiles
        cls.dept_a = DoctorDepartment.objects.create(
            hospital=cls.hospital_a,
            name="General Medicine Alpha",
        )
        cls.dept_b = DoctorDepartment.objects.create(
            hospital=cls.hospital_b,
            name="General Medicine Beta",
        )

        cls.doctor1 = Doctor.objects.create(
            hospital=cls.hospital_a,
            department=cls.dept_a,
            employee=cls.emp_doc1,
            doctor_code="DOC-RX-001",
            first_name="Alice",
            last_name="Smith",
            gender=Doctor.Gender.FEMALE,
            phone="+8801700000081",
            consultation_fee=500.00,
            status=Doctor.Status.ACTIVE,
        )
        cls.doctor2 = Doctor.objects.create(
            hospital=cls.hospital_a,
            department=cls.dept_a,
            employee=cls.emp_doc2,
            doctor_code="DOC-RX-002",
            first_name="Bob",
            last_name="Jones",
            gender=Doctor.Gender.MALE,
            phone="+8801700000082",
            consultation_fee=500.00,
            status=Doctor.Status.ACTIVE,
        )
        cls.doctor_b = Doctor.objects.create(
            hospital=cls.hospital_b,
            department=cls.dept_b,
            employee=cls.emp_doc_b,
            doctor_code="DOC-RX-B001",
            first_name="Charlie",
            last_name="Brown",
            gender=Doctor.Gender.MALE,
            phone="+8801700000083",
            consultation_fee=600.00,
            status=Doctor.Status.ACTIVE,
        )

        # 4. Patients & PatientVisits in Hospital A
        cls.patient1 = Patient.objects.create(
            hospital=cls.hospital_a,
            patient_number="PAT-RX-001",
            first_name="John",
            last_name="Doe",
            gender="M",
            date_of_birth="1990-01-01",
            phone="01811111111",
        )
        cls.visit1 = PatientVisit.objects.create(
            hospital=cls.hospital_a,
            patient=cls.patient1,
            visit_number="VISIT-RX-001",
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )

        # Consultation for Doctor 1
        cls.consultation1 = Consultation.objects.create(
            hospital=cls.hospital_a,
            patient_visit=cls.visit1,
            doctor=cls.doctor1,
            complaints="Cough and mild fever",
            examination_notes="Lungs clear, throat congested",
            advice="Rest and plenty of warm fluids",
        )

        # Second Consultation for Doctor 2
        cls.patient2 = Patient.objects.create(
            hospital=cls.hospital_a,
            patient_number="PAT-RX-002",
            first_name="Jane",
            last_name="Roe",
            gender="F",
            date_of_birth="1992-05-12",
            phone="01822222222",
        )
        cls.visit2 = PatientVisit.objects.create(
            hospital=cls.hospital_a,
            patient=cls.patient2,
            visit_number="VISIT-RX-002",
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        cls.consultation2 = Consultation.objects.create(
            hospital=cls.hospital_a,
            patient_visit=cls.visit2,
            doctor=cls.doctor2,
            complaints="Headache and fatigue",
        )

        # 5. Pharmacy setup in Hospital A & B
        cls.med_cat_a = MedicineCategory.objects.create(
            hospital=cls.hospital_a,
            name="Antibiotics",
        )
        cls.med_cat_b = MedicineCategory.objects.create(
            hospital=cls.hospital_b,
            name="Antibiotics Beta",
        )
        cls.manufacturer_a = Manufacturer.objects.create(
            hospital=cls.hospital_a,
            name="Square Pharma",
        )
        cls.medicine_a1 = Medicine.objects.create(
            hospital=cls.hospital_a,
            category=cls.med_cat_a,
            manufacturer=cls.manufacturer_a,
            medicine_code="MED-A-001",
            name="Amoxicillin 500mg",
            generic_name="Amoxicillin",
            medicine_type=Medicine.MedicineType.CAPSULE,
            strength="500mg",
            is_active=True,
        )
        cls.medicine_a_inactive = Medicine.objects.create(
            hospital=cls.hospital_a,
            category=cls.med_cat_a,
            manufacturer=cls.manufacturer_a,
            medicine_code="MED-A-002",
            name="Discontinued Med",
            generic_name="Old Generic",
            medicine_type=Medicine.MedicineType.TABLET,
            strength="10mg",
            is_active=False,
        )
        cls.medicine_b = Medicine.objects.create(
            hospital=cls.hospital_b,
            category=cls.med_cat_b,
            medicine_code="MED-B-001",
            name="Beta Med 250mg",
            generic_name="Beta Generic",
            medicine_type=Medicine.MedicineType.TABLET,
            strength="250mg",
            is_active=True,
        )

    def setUp(self):
        self.client = APIClient()

    # =========================================================================
    # 1. FUNCTIONAL TESTS
    # =========================================================================

    def test_doctor_create_prescription_success(self):
        """Doctor 1 successfully issues a prescription for their active consultation."""
        self.client.force_login(self.user_doc1)
        url = "/api/clinic/prescriptions/"
        payload = {
            "hospital": str(self.hospital_a.id),
            "consultation": str(self.consultation1.id),
            "notes": "Take medications after meals.",
        }
        res = self.client.post(
            url, payload, format="json", HTTP_X_HOSPITAL_ID=str(self.hospital_a.id)
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["notes"], "Take medications after meals.")
        self.assertEqual(res.data["doctor_name"], "Alice Smith")
        self.assertEqual(res.data["patient_name"], "John Doe")
        self.assertEqual(res.data["patient_number"], "PAT-RX-001")
        self.assertEqual(res.data["is_completed"], False)

        rx = Prescription.objects.get(pk=res.data["id"])
        self.assertEqual(rx.consultation, self.consultation1)
        self.assertEqual(rx.hospital, self.hospital_a)

    def test_doctor_create_prescription_item_success(self):
        """Doctor 1 successfully creates a prescription item with valid dosage and duration."""
        prescription = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=self.consultation1,
            notes="Take as prescribed.",
        )
        self.client.force_login(self.user_doc1)
        url = "/api/clinic/prescription-items/"
        payload = {
            "hospital": str(self.hospital_a.id),
            "prescription": str(prescription.id),
            "medicine_id": str(self.medicine_a1.id),
            "dosage": "1 capsule",
            "frequency": "1-0-1",
            "duration_days": 7,
            "quantity": 14,
            "instructions": "Take after meals with water",
        }
        res = self.client.post(
            url, payload, format="json", HTTP_X_HOSPITAL_ID=str(self.hospital_a.id)
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["dosage"], "1 capsule")
        self.assertEqual(res.data["frequency"], "1-0-1")
        self.assertEqual(res.data["duration_days"], 7)
        self.assertEqual(res.data["quantity"], 14)
        self.assertEqual(res.data["medicine_name"], "Amoxicillin 500mg")
        self.assertEqual(res.data["medicine_generic_name"], "Amoxicillin")

    def test_manual_medicine_prescription_item(self):
        """A non-catalog medicine is stored as manual prescription text."""
        prescription = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=self.consultation1,
        )
        self.client.force_login(self.user_doc1)
        url = "/api/clinic/prescription-items/"
        payload = {
            "hospital": str(self.hospital_a.id),
            "prescription": str(prescription.id),
            "manual_medicine_name": "Herbal cough syrup",
            "manual_medicine_details": "Use the locally supplied preparation",
            "dosage": "5 ml",
            "frequency": "Three times daily",
            "duration_days": 5,
            "quantity": 1,
            "instructions": "Warm saline gargle",
        }
        res = self.client.post(
            url, payload, format="json", HTTP_X_HOSPITAL_ID=str(self.hospital_a.id)
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(res.data["medicine_id"])
        self.assertEqual(res.data["manual_medicine_name"], "Herbal cough syrup")

    def test_prescription_item_requires_catalog_or_manual_medicine(self):
        prescription = Prescription.objects.create(
            hospital=self.hospital_a, consultation=self.consultation1,
        )
        self.client.force_login(self.user_doc1)
        url = "/api/clinic/prescription-items/"
        base = {
            "hospital": str(self.hospital_a.id),
            "prescription": str(prescription.id),
            "dosage": "1 tab", "frequency": "OD", "duration_days": 5,
            "quantity": 5,
        }
        missing = self.client.post(url, base, format="json", HTTP_X_HOSPITAL_ID=str(self.hospital_a.id))
        self.assertEqual(missing.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("manual_medicine_name", missing.data)

        conflicting = {
            **base,
            "medicine_id": str(self.medicine_a1.id),
            "manual_medicine_name": "Different medicine",
        }
        response = self.client.post(url, conflicting, format="json", HTTP_X_HOSPITAL_ID=str(self.hospital_a.id))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("manual_medicine_name", response.data)

    def test_consultation_detail_includes_nested_prescriptions(self):
        """ConsultationSerializer correctly includes nested prescriptions and items."""
        rx = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=self.consultation1,
            notes="Initial prescription",
        )
        PrescriptionItem.objects.create(
            hospital=self.hospital_a,
            prescription=rx,
            medicine_id=self.medicine_a1.id,
            dosage="500mg",
            frequency="1-0-1",
            duration_days=5,
            quantity=10,
        )
        self.client.force_login(self.user_doc1)
        url = f"/api/clinic/consultations/{self.consultation1.id}/"
        res = self.client.get(url, HTTP_X_HOSPITAL_ID=str(self.hospital_a.id))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("prescriptions", res.data)
        self.assertEqual(len(res.data["prescriptions"]), 1)
        self.assertEqual(len(res.data["prescriptions"][0]["items"]), 1)
        self.assertEqual(res.data["prescriptions"][0]["items"][0]["dosage"], "500mg")

    def test_nurse_and_pharmacist_can_view_prescriptions(self):
        """Nurses and Pharmacists have read-only access to prescriptions for administration/dispensing."""
        Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=self.consultation1,
            notes="Dispense 14 capsules",
        )
        # 1. Pharmacist
        self.client.force_login(self.user_pharmacist)
        res = self.client.get(
            "/api/clinic/prescriptions/", HTTP_X_HOSPITAL_ID=str(self.hospital_a.id)
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data["results"] if "results" in res.data else res.data), 1)

        # 2. Nurse
        self.client.force_login(self.user_nurse)
        res_nurse = self.client.get(
            "/api/clinic/prescriptions/", HTTP_X_HOSPITAL_ID=str(self.hospital_a.id)
        )
        self.assertEqual(res_nurse.status_code, status.HTTP_200_OK)

    # =========================================================================
    # 2. SECURITY & AUTHORIZATION TESTS
    # =========================================================================

    def test_receptionist_forbidden_from_prescriptions(self):
        """Reception staff are strictly forbidden from accessing prescriptions and items."""
        prescription = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=self.consultation1,
        )
        self.client.force_login(self.user_receptionist)

        # List prescriptions
        res_list = self.client.get(
            "/api/clinic/prescriptions/", HTTP_X_HOSPITAL_ID=str(self.hospital_a.id)
        )
        self.assertEqual(res_list.status_code, status.HTTP_403_FORBIDDEN)

        # Create prescription
        res_create = self.client.post(
            "/api/clinic/prescriptions/",
            {"hospital": str(self.hospital_a.id), "consultation": str(self.consultation1.id)},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_create.status_code, status.HTTP_403_FORBIDDEN)

        # Create prescription item
        res_item = self.client.post(
            "/api/clinic/prescription-items/",
            {
                "hospital": str(self.hospital_a.id),
                "prescription": str(prescription.id),
                "dosage": "1 tab",
                "frequency": "OD",
                "duration_days": 3,
                "quantity": 3,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_item.status_code, status.HTTP_403_FORBIDDEN)

    def test_doctor_cannot_prescribe_for_other_doctors_consultation(self):
        """Doctor 2 cannot issue a prescription for Doctor 1's consultation."""
        self.client.force_login(self.user_doc2)
        url = "/api/clinic/prescriptions/"
        payload = {
            "hospital": str(self.hospital_a.id),
            "consultation": str(self.consultation1.id),
            "notes": "Unauthorized note",
        }
        res = self.client.post(
            url, payload, format="json", HTTP_X_HOSPITAL_ID=str(self.hospital_a.id)
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_doctor_cannot_update_or_delete_other_doctors_prescription(self):
        """Doctor 2 cannot update or delete Doctor 1's prescription."""
        prescription = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=self.consultation1,
            notes="Doctor 1 instructions",
        )
        self.client.force_login(self.user_doc2)

        # Update attempt
        res_update = self.client.patch(
            f"/api/clinic/prescriptions/{prescription.id}/",
            {"notes": "Doctor 2 modification"},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        # Should be 404 (scoped queryset) or 403 (permission denied)
        self.assertIn(res_update.status_code, [status.HTTP_404_NOT_FOUND, status.HTTP_403_FORBIDDEN])

        # Delete attempt (hard DELETE disabled -> 405)
        res_delete = self.client.delete(
            f"/api/clinic/prescriptions/{prescription.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_delete.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertTrue(Prescription.objects.filter(id=prescription.id).exists())

    def test_cross_hospital_isolation(self):
        """Doctor from Hospital B cannot view, create, or alter prescriptions in Hospital A."""
        prescription = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=self.consultation1,
        )
        self.client.force_login(self.user_doc_b)

        # Cross-hospital retrieve
        res = self.client.get(
            f"/api/clinic/prescriptions/{prescription.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        # Cross-hospital create
        res_create = self.client.post(
            "/api/clinic/prescriptions/",
            {"hospital": str(self.hospital_a.id), "consultation": str(self.consultation1.id)},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_create.status_code, status.HTTP_403_FORBIDDEN)

    # =========================================================================
    # 3. INTEGRITY & COMPLETED RECORD TESTS
    # =========================================================================

    def test_reparenting_consultation_or_hospital_rejected(self):
        """Prescription cannot be re-parented to another consultation or hospital."""
        prescription = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=self.consultation1,
            notes="Original",
        )
        self.client.force_login(self.user_doc1)

        # Attempt to change consultation
        res = self.client.patch(
            f"/api/clinic/prescriptions/{prescription.id}/",
            {"consultation": str(self.consultation2.id)},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("consultation", res.data)

        # Attempt to change hospital
        res_hosp = self.client.patch(
            f"/api/clinic/prescriptions/{prescription.id}/",
            {"hospital": str(self.hospital_b.id)},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_hosp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("hospital", res_hosp.data)

    def test_completed_consultation_blocks_prescription_creation(self):
        """Prescriptions cannot be created on a completed consultation."""
        # Complete consultation 1
        self.visit1.status = PatientVisit.Status.COMPLETED
        self.visit1.save(update_fields=["status"])
        self.assertTrue(self.consultation1.is_completed)

        self.client.force_login(self.user_doc1)
        url = "/api/clinic/prescriptions/"
        payload = {
            "hospital": str(self.hospital_a.id),
            "consultation": str(self.consultation1.id),
            "notes": "Late prescription",
        }
        res = self.client.post(
            url, payload, format="json", HTTP_X_HOSPITAL_ID=str(self.hospital_a.id)
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_completed_consultation_blocks_prescription_and_item_modifications(self):
        """Once consultation is completed, existing prescriptions and items cannot be updated or deleted."""
        prescription = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=self.consultation1,
            notes="Before completion",
        )
        item = PrescriptionItem.objects.create(
            hospital=self.hospital_a,
            prescription=prescription,
            dosage="1 tab",
            frequency="OD",
            duration_days=5,
            quantity=5,
        )

        # Complete the consultation
        self.visit1.status = PatientVisit.Status.COMPLETED
        self.visit1.save(update_fields=["status"])
        self.assertTrue(self.consultation1.is_completed)

        self.client.force_login(self.user_doc1)

        # 1. Update prescription notes -> rejected
        res_rx_patch = self.client.patch(
            f"/api/clinic/prescriptions/{prescription.id}/",
            {"notes": "Modified after completion"},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_rx_patch.status_code, status.HTTP_400_BAD_REQUEST)

        # 2. Delete prescription -> disabled (405) and preserves items
        res_rx_del = self.client.delete(
            f"/api/clinic/prescriptions/{prescription.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_rx_del.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertTrue(Prescription.objects.filter(id=prescription.id).exists())
        self.assertTrue(PrescriptionItem.objects.filter(id=item.id).exists())

        # 3. Add item to prescription -> rejected
        res_add_item = self.client.post(
            "/api/clinic/prescription-items/",
            {
                "hospital": str(self.hospital_a.id),
                "prescription": str(prescription.id),
                "dosage": "2 tabs",
                "frequency": "BD",
                "duration_days": 3,
                "quantity": 6,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_add_item.status_code, status.HTTP_400_BAD_REQUEST)

        # 4. Update item -> rejected
        res_item_patch = self.client.patch(
            f"/api/clinic/prescription-items/{item.id}/",
            {"dosage": "500mg"},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_item_patch.status_code, status.HTTP_400_BAD_REQUEST)

        # 5. Delete item -> rejected
        res_item_del = self.client.delete(
            f"/api/clinic/prescription-items/{item.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_item_del.status_code, status.HTTP_403_FORBIDDEN)

    # =========================================================================
    # 4. VALIDATION & FILTERING TESTS
    # =========================================================================

    def test_prescription_item_validation(self):
        """Duration must be >= 1, quantity >= 1, dosage and frequency non-blank."""
        prescription = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=self.consultation1,
        )
        self.client.force_login(self.user_doc1)
        url = "/api/clinic/prescription-items/"

        # Zero duration
        res = self.client.post(
            url,
            {
                "hospital": str(self.hospital_a.id),
                "prescription": str(prescription.id),
                "dosage": "1 tab",
                "frequency": "OD",
                "duration_days": 0,
                "quantity": 5,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("duration_days", res.data)

        # Zero quantity
        res_qty = self.client.post(
            url,
            {
                "hospital": str(self.hospital_a.id),
                "prescription": str(prescription.id),
                "dosage": "1 tab",
                "frequency": "OD",
                "duration_days": 5,
                "quantity": 0,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_qty.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("quantity", res_qty.data)

        # Blank dosage
        res_dose = self.client.post(
            url,
            {
                "hospital": str(self.hospital_a.id),
                "prescription": str(prescription.id),
                "dosage": "   ",
                "frequency": "OD",
                "duration_days": 5,
                "quantity": 5,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_dose.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("dosage", res_dose.data)

    def test_inactive_and_foreign_medicine_rejected(self):
        """Prescription item rejects inactive medicines and medicines from foreign hospitals."""
        prescription = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=self.consultation1,
        )
        self.client.force_login(self.user_doc1)
        url = "/api/clinic/prescription-items/"

        # Inactive medicine
        res_inactive = self.client.post(
            url,
            {
                "hospital": str(self.hospital_a.id),
                "prescription": str(prescription.id),
                "medicine_id": str(self.medicine_a_inactive.id),
                "dosage": "1 tab",
                "frequency": "OD",
                "duration_days": 5,
                "quantity": 5,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_inactive.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("medicine_id", res_inactive.data)

        # Foreign hospital medicine
        res_foreign = self.client.post(
            url,
            {
                "hospital": str(self.hospital_a.id),
                "prescription": str(prescription.id),
                "medicine_id": str(self.medicine_b.id),
                "dosage": "1 tab",
                "frequency": "OD",
                "duration_days": 5,
                "quantity": 5,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_foreign.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("medicine_id", res_foreign.data)

    def test_filtering_prescriptions_by_consultation_and_patient(self):
        """Prescriptions can be filtered by consultation_id or patient_id query parameters."""
        rx1 = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=self.consultation1,
        )
        rx2 = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=self.consultation2,
        )

        # Hospital admin can see all
        self.client.force_login(self.user_admin)

        # Filter by consultation
        res_c = self.client.get(
            f"/api/clinic/prescriptions/?consultation_id={self.consultation1.id}",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_c.status_code, status.HTTP_200_OK)
        results_c = res_c.data["results"] if isinstance(res_c.data, dict) and "results" in res_c.data else res_c.data
        self.assertEqual(len(results_c), 1)
        self.assertEqual(results_c[0]["id"], str(rx1.id))

        # Filter by patient
        res_p = self.client.get(
            f"/api/clinic/prescriptions/?patient_id={self.patient2.id}",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_p.status_code, status.HTTP_200_OK)
        results_p = res_p.data["results"] if isinstance(res_p.data, dict) and "results" in res_p.data else res_p.data
        self.assertEqual(len(results_p), 1)
        self.assertEqual(results_p[0]["id"], str(rx2.id))

    def test_l1_clinic_hard_delete_disabled_and_schedule_delete_preserved(self):
        from apps.clinic.models import Appointment, DoctorSchedule
        import datetime

        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        rx = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=self.consultation1,
        )
        appt = Appointment.objects.create(
            hospital=self.hospital_a,
            patient=self.patient1,
            doctor=self.consultation1.doctor,
            appointment_date=timezone.localdate(),
            appointment_time=datetime.time(10, 0),
        )
        schedule = DoctorSchedule.objects.create(
            hospital=self.hospital_a,
            doctor=self.consultation1.doctor,
            weekday=(timezone.localdate().weekday() + 1) % 7,
            start_time=datetime.time(9, 0),
            end_time=datetime.time(12, 0),
            slot_minutes=15,
            max_patients=12,
            valid_from=timezone.localdate(),
        )

        self.client.force_login(self.user_admin)
        for url in (
            f"/api/clinic/appointments/{appt.id}/",
            f"/api/clinic/consultations/{self.consultation1.id}/",
            f"/api/clinic/prescriptions/{rx.id}/",
        ):
            res = self.client.delete(url, **headers)
            self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED, url)

        self.assertTrue(Appointment.objects.filter(id=appt.id).exists())
        self.assertTrue(Consultation.objects.filter(id=self.consultation1.id).exists())
        self.assertTrue(Prescription.objects.filter(id=rx.id).exists())

        # DoctorSchedule deletion remains allowed for Hospital Admin
        sched_del = self.client.delete(f"/api/clinic/schedules/{schedule.id}/", **headers)
        self.assertEqual(sched_del.status_code, status.HTTP_204_NO_CONTENT)
