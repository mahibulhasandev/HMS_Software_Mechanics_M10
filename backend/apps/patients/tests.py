import datetime
import uuid
from django.urls import reverse
from django.utils import timezone
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase

from apps.hospitals.models import Hospital
from apps.patients.models import Patient, PatientVisit
from apps.patients.services import resolve_hospital_local_date
from apps.core.models import (
    Employee,
    EmployeeRole,
    ApprovalStatus,
    EmploymentStatus,
)

User = get_user_model()


class PatientSecurityAndRBACTests(APITestCase):
    """
    Security and RBAC test suite for Patient and PatientVisit endpoints:
    1. Anonymous access rejected (401).
    2. Unapproved employee rejected (403).
    3. Inactive employee rejected (403).
    4. Cross-hospital patient isolation (Hospital A cannot view, update, delete Hospital B patients).
    5. Cross-hospital patient visit isolation.
    6. Role-based permissions (Admin, Doctor, Nurse, Receptionist, Accountant/Lab Tech).
    7. Patient registration cannot assign unauthorized hospital.
    8. Cross-hospital patient-visit creation rejection (patient belonging to Hospital B cannot be assigned to Hospital A visit).
    9. Delete operations restricted strictly to Hospital Admin.
    10. Existing functionality (validation, update, delete with visits).
    """

    @classmethod
    def setUpTestData(cls):
        # 1. Setup two distinct hospital tenants
        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-A-SEC",
            name="Hospital Alpha",
            address="Dhaka, Bangladesh",
            phone="01710000001",
            email="info@alpha.org",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-B-SEC",
            name="Hospital Beta",
            address="Sylhet, Bangladesh",
            phone="01720000002",
            email="info@beta.org",
        )

        # 2. Staff in Hospital A:
        # 2.1 Hospital Admin
        cls.admin_a_user = User.objects.create_user(
            email="admin.a@alpha.org",
            phone="+8801710000001",
            password="AdminPassword123!",
            first_name="Admin",
            last_name="Alpha",
        )
        cls.admin_a_emp = Employee.objects.create(
            user=cls.admin_a_user,
            hospital=cls.hospital_a,
            employee_id="ADM-A-01",
            designation="Administrator",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # 2.2 Doctor
        cls.doctor_a_user = User.objects.create_user(
            email="doctor.a@alpha.org",
            phone="+8801710000002",
            password="DoctorPassword123!",
            first_name="Doctor",
            last_name="Alpha",
        )
        cls.doctor_a_emp = Employee.objects.create(
            user=cls.doctor_a_user,
            hospital=cls.hospital_a,
            employee_id="DOC-A-01",
            designation="Physician",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # 2.3 Nurse
        cls.nurse_a_user = User.objects.create_user(
            email="nurse.a@alpha.org",
            phone="+8801710000003",
            password="NursePassword123!",
            first_name="Nurse",
            last_name="Alpha",
        )
        cls.nurse_a_emp = Employee.objects.create(
            user=cls.nurse_a_user,
            hospital=cls.hospital_a,
            employee_id="NUR-A-01",
            designation="Head Nurse",
            role=EmployeeRole.NURSE,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # 2.4 Receptionist
        cls.receptionist_a_user = User.objects.create_user(
            email="reception.a@alpha.org",
            phone="+8801710000004",
            password="ReceptionPassword123!",
            first_name="Reception",
            last_name="Alpha",
        )
        cls.receptionist_a_emp = Employee.objects.create(
            user=cls.receptionist_a_user,
            hospital=cls.hospital_a,
            employee_id="REC-A-01",
            designation="Front Desk",
            role=EmployeeRole.RECEPTIONIST,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # 2.5 Accountant (Unauthorized for direct clinical patient management)
        cls.accountant_a_user = User.objects.create_user(
            email="accountant.a@alpha.org",
            phone="+8801710000005",
            password="AccountantPassword123!",
            first_name="Accountant",
            last_name="Alpha",
        )
        cls.accountant_a_emp = Employee.objects.create(
            user=cls.accountant_a_user,
            hospital=cls.hospital_a,
            employee_id="ACC-A-01",
            designation="Accounts Officer",
            role=EmployeeRole.ACCOUNTANT,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # 2.6 Unapproved Staff
        cls.unapproved_user = User.objects.create_user(
            email="unapproved@alpha.org",
            phone="+8801710000006",
            password="UnapprovedPass123!",
        )
        cls.unapproved_emp = Employee.objects.create(
            user=cls.unapproved_user,
            hospital=cls.hospital_a,
            employee_id="PEN-A-01",
            designation="Intern",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.PENDING,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # 2.7 Inactive/Suspended Staff
        cls.suspended_user = User.objects.create_user(
            email="suspended@alpha.org",
            phone="+8801710000007",
            password="SuspendedPass123!",
        )
        cls.suspended_emp = Employee.objects.create(
            user=cls.suspended_user,
            hospital=cls.hospital_a,
            employee_id="SUS-A-01",
            designation="Former Nurse",
            role=EmployeeRole.NURSE,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.SUSPENDED,
        )

        # 3. Staff in Hospital B:
        cls.admin_b_user = User.objects.create_user(
            email="admin.b@beta.org",
            phone="+8801720000001",
            password="AdminBPassword123!",
            first_name="Admin",
            last_name="Beta",
        )
        cls.admin_b_emp = Employee.objects.create(
            user=cls.admin_b_user,
            hospital=cls.hospital_b,
            employee_id="ADM-B-01",
            designation="Administrator",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # 4. Seed Patients:
        # Patient in Hospital A
        cls.patient_a = Patient.objects.create(
            hospital=cls.hospital_a,
            patient_number="PAT-A-001",
            first_name="Alice",
            last_name="Alpha",
            date_of_birth="1990-01-01",
            gender="female",
            phone="01711111111",
            status="active",
        )
        # Patient in Hospital B
        cls.patient_b = Patient.objects.create(
            hospital=cls.hospital_b,
            patient_number="PAT-B-001",
            first_name="Bob",
            last_name="Beta",
            date_of_birth="1992-02-02",
            gender="male",
            phone="01722222222",
            status="active",
        )

        # 5. Seed Patient Visits:
        cls.visit_a = PatientVisit.objects.create(
            hospital=cls.hospital_a,
            patient=cls.patient_a,
            visit_number="VIS-A-001",
            visit_type="opd",
            visit_date=timezone.now(),
            chief_complaint="Fever",
            status="registered",
        )
        cls.visit_b = PatientVisit.objects.create(
            hospital=cls.hospital_b,
            patient=cls.patient_b,
            visit_number="VIS-B-001",
            visit_type="opd",
            visit_date=timezone.now(),
            chief_complaint="Headache",
            status="registered",
        )

    # --------------------------------------------------------------------------
    # 1. AUTHENTICATION & MEMBERSHIP CHECKS
    # --------------------------------------------------------------------------

    def test_anonymous_requests_rejected(self):
        """Unauthenticated requests must be rejected (401 or 403)."""
        list_url = reverse("patient-list")
        res = self.client.get(list_url)
        self.assertIn(res.status_code, [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN])

        detail_url = reverse("patient-detail", args=[self.patient_a.id])
        res = self.client.get(detail_url)
        self.assertIn(res.status_code, [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN])

        visit_list_url = reverse("patient-visit-list")
        res = self.client.get(visit_list_url)
        self.assertIn(res.status_code, [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN])

    def test_unapproved_employee_rejected(self):
        """User with pending approval cannot access patient endpoints."""
        self.client.force_authenticate(user=self.unapproved_user)
        res = self.client.get(
            reverse("patient-list"),
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_inactive_employee_rejected(self):
        """Suspended employee cannot access patient endpoints."""
        self.client.force_authenticate(user=self.suspended_user)
        res = self.client.get(
            reverse("patient-list"),
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_unauthorized_role_rejected(self):
        """Accountant role is not in PATIENT_READ_ROLES and cannot access clinical patient lists."""
        self.client.force_authenticate(user=self.accountant_a_user)
        res = self.client.get(
            reverse("patient-list"),
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    # --------------------------------------------------------------------------
    # 2. CROSS-HOSPITAL TENANT ISOLATION
    # --------------------------------------------------------------------------

    def test_hospital_isolation_patient_list(self):
        """Staff in Hospital A only sees Hospital A patients."""
        self.client.force_authenticate(user=self.doctor_a_user)
        res = self.client.get(
            reverse("patient-list"),
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        patient_ids = [p["id"] for p in res.data]
        self.assertIn(str(self.patient_a.id), patient_ids)
        self.assertNotIn(str(self.patient_b.id), patient_ids)

    def test_hospital_isolation_patient_retrieve(self):
        """Staff in Hospital A cannot retrieve Hospital B patient by ID (404 Not Found)."""
        self.client.force_authenticate(user=self.doctor_a_user)
        res = self.client.get(
            reverse("patient-detail", args=[self.patient_b.id]),
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_cross_hospital_update_blocked(self):
        """Staff in Hospital A cannot update a Hospital B patient."""
        self.client.force_authenticate(user=self.doctor_a_user)
        res = self.client.patch(
            reverse("patient-detail", args=[self.patient_b.id]),
            {"first_name": "Tampered"},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)
        self.patient_b.refresh_from_db()
        self.assertEqual(self.patient_b.first_name, "Bob")

    def test_cross_hospital_visit_isolation(self):
        """Staff in Hospital A cannot view Hospital B visits."""
        self.client.force_authenticate(user=self.doctor_a_user)
        res = self.client.get(
            reverse("patient-visit-list"),
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        visit_ids = [v["id"] for v in res.data]
        self.assertIn(str(self.visit_a.id), visit_ids)
        self.assertNotIn(str(self.visit_b.id), visit_ids)

        # Direct detail access
        detail_res = self.client.get(
            reverse("patient-visit-detail", args=[self.visit_b.id]),
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(detail_res.status_code, status.HTTP_404_NOT_FOUND)

    def test_spoofed_hospital_header_rejected(self):
        """User from Hospital A cannot pass Hospital B in X-Hospital-ID header."""
        self.client.force_authenticate(user=self.doctor_a_user)
        res = self.client.get(
            reverse("patient-list"),
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),  # Spoofed
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    # --------------------------------------------------------------------------
    # 3. RBAC & PERMISSION SPECIFIC TESTS
    # --------------------------------------------------------------------------

    def test_doctor_can_create_and_update_patient(self):
        """Doctor has full create and update rights for patients in their hospital."""
        self.client.force_authenticate(user=self.doctor_a_user)
        url = reverse("patient-list")
        data = {
            "hospital": str(self.hospital_a.id),
            "patient_number": "PAT-DOC-001",
            "first_name": "Charlie",
            "last_name": "Brown",
            "gender": "male",
            "phone": "01733333333",
            "status": "active",
        }
        res = self.client.post(url, data, format="json", HTTP_X_HOSPITAL_ID=str(self.hospital_a.id))
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        created_id = res.data["id"]
        # Update
        patch_res = self.client.patch(
            reverse("patient-detail", args=[created_id]),
            {"last_name": "Updated"},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.data["last_name"], "Updated")

    def test_nurse_and_receptionist_can_create_patient(self):
        """Nurse and Receptionist can register new patients."""
        for u in [self.nurse_a_user, self.receptionist_a_user]:
            self.client.force_authenticate(user=u)
            p_num = f"PAT-{u.id.hex[:6]}"
            res = self.client.post(
                reverse("patient-list"),
                {
                    "hospital": str(self.hospital_a.id),
                    "patient_number": p_num,
                    "first_name": "Test",
                    "gender": "female",
                    "phone": "01744444444",
                    "status": "active",
                },
                format="json",
                HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
            )
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)

    def test_non_admin_cannot_delete_patient(self):
        """Doctors, nurses, and receptionists cannot DELETE patients (strictly Admin)."""
        temp_patient = Patient.objects.create(
            hospital=self.hospital_a,
            patient_number="PAT-DEL-TEMP",
            first_name="Temp",
            gender="male",
            phone="01755555555",
            status="active",
        )
        for u in [self.doctor_a_user, self.nurse_a_user, self.receptionist_a_user]:
            self.client.force_authenticate(user=u)
            res = self.client.delete(
                reverse("patient-detail", args=[temp_patient.id]),
                HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
            )
            self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        # Hospital Admin can delete patient
        self.client.force_authenticate(user=self.admin_a_user)
        admin_del_res = self.client.delete(
            reverse("patient-detail", args=[temp_patient.id]),
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(admin_del_res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Patient.objects.filter(id=temp_patient.id).exists())

    def test_patient_cannot_be_deleted_with_visits(self):
        """Even Hospital Admin cannot delete patient if visit records exist."""
        self.client.force_authenticate(user=self.admin_a_user)
        res = self.client.delete(
            reverse("patient-detail", args=[self.patient_a.id]),
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("historical visit, appointment, or pharmacy records exist", str(res.data))
        self.assertTrue(Patient.objects.filter(id=self.patient_a.id).exists())

    def test_patient_registration_cannot_assign_unauthorized_hospital(self):
        """Staff from Hospital A cannot create a patient assigned to Hospital B."""
        self.client.force_authenticate(user=self.doctor_a_user)
        res = self.client.post(
            reverse("patient-list"),
            {
                "hospital": str(self.hospital_b.id),  # Hospital B!
                "patient_number": "PAT-ILLEGAL-01",
                "first_name": "Illegal",
                "gender": "male",
                "phone": "01766666666",
                "status": "active",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Patient.objects.filter(patient_number="PAT-ILLEGAL-01").exists())

    def test_visit_rejects_patient_from_another_hospital(self):
        """PatientVisit cannot link a patient from another hospital."""
        self.client.force_authenticate(user=self.doctor_a_user)
        res = self.client.post(
            reverse("patient-visit-list"),
            {
                "hospital": str(self.hospital_a.id),
                "patient": str(self.patient_b.id),  # Patient belongs to Hospital B!
                "visit_number": "VIS-INVALID-001",
                "visit_type": "opd",
                "visit_date": timezone.now().isoformat(),
                "status": "registered",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("patient", res.data)

    def test_visit_number_is_server_generated_on_create(self):
        """POST /api/patient-visits/ generates VIS-YYYYMMDD-0001 on the backend."""
        self.client.force_authenticate(user=self.receptionist_a_user)
        now = timezone.now()
        res = self.client.post(
            reverse("patient-visit-list"),
            {
                "hospital": str(self.hospital_a.id),
                "patient": str(self.patient_a.id),
                "visit_type": "opd",
                "visit_date": now.isoformat(),
                "status": "registered",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        expected_prefix = f"VIS-{resolve_hospital_local_date(self.hospital_a, now).strftime('%Y%m%d')}-"
        self.assertEqual(res.data["visit_number"], f"{expected_prefix}0001")

    def test_client_supplied_visit_number_is_ignored(self):
        """Client-supplied visit_number cannot override backend sequence generation."""
        self.client.force_authenticate(user=self.receptionist_a_user)
        now = timezone.now()
        res = self.client.post(
            reverse("patient-visit-list"),
            {
                "hospital": str(self.hospital_a.id),
                "patient": str(self.patient_a.id),
                "visit_number": "CLIENT-SPOOF-9999",
                "visit_type": "opd",
                "visit_date": now.isoformat(),
                "status": "registered",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertNotEqual(res.data["visit_number"], "CLIENT-SPOOF-9999")
        expected_prefix = f"VIS-{resolve_hospital_local_date(self.hospital_a, now).strftime('%Y%m%d')}-"
        self.assertTrue(res.data["visit_number"].startswith(expected_prefix))

    def test_same_day_visits_in_different_hospitals_start_at_0001(self):
        """Hospital-specific sequences start independently at 0001 on the same day."""
        now = timezone.now()
        today_str_a = resolve_hospital_local_date(self.hospital_a, now).strftime("%Y%m%d")
        today_str_b = resolve_hospital_local_date(self.hospital_b, now).strftime("%Y%m%d")

        self.client.force_authenticate(user=self.receptionist_a_user)
        res_a = self.client.post(
            reverse("patient-visit-list"),
            {
                "hospital": str(self.hospital_a.id),
                "patient": str(self.patient_a.id),
                "visit_type": "opd",
                "visit_date": now.isoformat(),
                "status": "registered",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_a.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_a.data["visit_number"], f"VIS-{today_str_a}-0001")

        self.client.force_authenticate(user=self.admin_b_user)
        res_b = self.client.post(
            reverse("patient-visit-list"),
            {
                "hospital": str(self.hospital_b.id),
                "patient": str(self.patient_b.id),
                "visit_type": "opd",
                "visit_date": now.isoformat(),
                "status": "registered",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertEqual(res_b.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_b.data["visit_number"], f"VIS-{today_str_b}-0001")

    def test_asia_dhaka_midnight_boundary_numbering(self):
        """UTC 2026-12-23T18:05:00Z is 2026-12-24 00:05+06:00 in Asia/Dhaka."""
        from unittest.mock import patch

        self.hospital_a.timezone = "Asia/Dhaka"
        self.hospital_a.save(update_fields=["timezone"])
        boundary_utc = datetime.datetime(2026, 12, 23, 18, 5, 0, tzinfo=datetime.timezone.utc)
        self.assertEqual(resolve_hospital_local_date(self.hospital_a, boundary_utc).strftime("%Y%m%d"), "20261224")

        self.client.force_authenticate(user=self.receptionist_a_user)
        with patch("django.utils.timezone.now", return_value=boundary_utc):
            pat_res = self.client.post(
                reverse("patient-list"),
                {
                    "hospital": str(self.hospital_a.id),
                    "first_name": "Midnight",
                    "last_name": "Boundary",
                    "gender": "male",
                    "phone": "01799990011",
                },
                format="json",
                HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
            )
            self.assertEqual(pat_res.status_code, status.HTTP_201_CREATED)
            self.assertTrue(pat_res.data["patient_number"].startswith("PAT-20261224-"))

            visit_res = self.client.post(
                reverse("patient-visit-list"),
                {
                    "hospital": str(self.hospital_a.id),
                    "patient": pat_res.data["id"],
                    "visit_type": "opd",
                    "visit_date": boundary_utc.isoformat(),
                    "status": "registered",
                },
                format="json",
                HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
            )
            self.assertEqual(visit_res.status_code, status.HTTP_201_CREATED)
            self.assertTrue(visit_res.data["visit_number"].startswith("VIS-20261224-"))

    def test_creating_consultation_on_completed_patient_visit_is_rejected(self):
        """Creating a Consultation on a COMPLETED PatientVisit returns 400 Bad Request."""
        from apps.doctors.models import Doctor, DoctorDepartment

        dept = DoctorDepartment.objects.create(
            hospital=self.hospital_a,
            name="General Medicine",
        )
        doctor = Doctor.objects.create(
            hospital=self.hospital_a,
            department=dept,
            employee=self.doctor_a_emp,
            doctor_code="DOC-PAT-TEST-01",
            first_name="Doctor",
            last_name="Alpha",
            gender=Doctor.Gender.MALE,
            phone="+8801710000002",
            status=Doctor.Status.ACTIVE,
        )
        completed_visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.COMPLETED,
        )

        self.client.force_authenticate(user=self.doctor_a_user)
        res = self.client.post(
            "/api/clinic/consultations/",
            {
                "hospital": str(self.hospital_a.id),
                "doctor": str(doctor.id),
                "patient_visit": str(completed_visit.id),
                "complaints": "Should not be allowed on completed visit",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("patient_visit", res.data)

    def test_cannot_manually_mark_active_visit_completed_via_api(self):
        """Ordinary API users cannot manually PATCH PatientVisit.status to COMPLETED."""
        visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-STAT-001",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        self.client.force_authenticate(user=self.doctor_a_user)
        res = self.client.patch(
            reverse("patient-visit-detail", args=[visit.id]),
            {"status": PatientVisit.Status.COMPLETED},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("status", res.data)
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.IN_PROGRESS)

    def test_cannot_reopen_completed_patient_visit_via_api(self):
        """Terminal COMPLETED PatientVisit cannot be reopened via PATCH/PUT."""
        visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-STAT-002",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.COMPLETED,
        )
        self.client.force_authenticate(user=self.doctor_a_user)
        res = self.client.patch(
            reverse("patient-visit-detail", args=[visit.id]),
            {"status": PatientVisit.Status.IN_PROGRESS},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("status", res.data)
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.COMPLETED)

    def test_cannot_reopen_cancelled_patient_visit_via_api(self):
        """Terminal CANCELLED PatientVisit cannot be reopened via PATCH/PUT."""
        visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-STAT-003",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.CANCELLED,
        )
        self.client.force_authenticate(user=self.doctor_a_user)
        res = self.client.patch(
            reverse("patient-visit-detail", args=[visit.id]),
            {"status": PatientVisit.Status.REGISTERED},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("status", res.data)
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.CANCELLED)

    def test_legitimate_visit_cancellation_via_api_still_works(self):
        """Registered or in-progress PatientVisit can be cancelled via dedicated cancel action."""
        visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-STAT-004",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.REGISTERED,
        )
        self.client.force_authenticate(user=self.receptionist_a_user)
        res = self.client.post(
            reverse("patient-visit-cancel", args=[visit.id]),
            {"reason": "Patient requested cancellation"},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.CANCELLED)
        self.assertEqual(visit.cancellation_reason, "Patient requested cancellation")
        self.assertIsNotNone(visit.cancelled_at)

    def test_l2_patient_visit_cancel_lifecycle_and_guards(self):
        from decimal import Decimal
        import uuid
        from apps.accounting.models import Invoice, InvoiceStatus
        from apps.accounting.rls import accounting_rls_context
        from apps.clinic.models import Consultation, Prescription
        from apps.diagnostic.models import DiagnosticReport, TestOrder
        from apps.doctors.models import Doctor, DoctorDepartment
        from apps.pharmacy.models import MedicineSale
        from apps.workflow.models import WorkflowInstance, WorkflowTask, WorkflowTransition
        from apps.workflow.services import WorkflowOrchestrator

        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        # 1. Generic PATCH status=cancelled blocked
        visit_patch = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L2-PATCH",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.REGISTERED,
        )
        self.client.force_authenticate(user=self.doctor_a_user)
        patch_res = self.client.patch(
            reverse("patient-visit-detail", args=[visit_patch.id]),
            {"status": PatientVisit.Status.CANCELLED},
            format="json",
            **headers_a,
        )
        self.assertEqual(patch_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("status", patch_res.data)
        visit_patch.refresh_from_db()
        self.assertEqual(visit_patch.status, PatientVisit.Status.REGISTERED)

        # 2. Missing/blank reason rejected; unauthorized role & cross-hospital rejected
        self.client.force_authenticate(user=self.receptionist_a_user)
        blank_res = self.client.post(
            reverse("patient-visit-cancel", args=[visit_patch.id]),
            {"reason": "   "},
            format="json",
            **headers_a,
        )
        self.assertEqual(blank_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("reason", blank_res.data)

        self.client.force_authenticate(user=self.doctor_a_user)
        doc_res = self.client.post(
            reverse("patient-visit-cancel", args=[visit_patch.id]),
            {"reason": "Doctor attempt"},
            format="json",
            **headers_a,
        )
        self.assertEqual(doc_res.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.admin_b_user)
        cross_res = self.client.post(
            reverse("patient-visit-cancel", args=[visit_patch.id]),
            {"reason": "Cross hospital attempt"},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertIn(cross_res.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))

        # 3. Valid cancellation syncs WorkflowInstance, open WorkflowTasks, and WorkflowTransition
        wf = WorkflowOrchestrator.ensure_workflow_for_visit(visit_patch)
        task, _ = WorkflowOrchestrator.create_task(
            workflow=wf,
            department_type="clinical",
            task_type=WorkflowTask.TaskType.CONSULTATION,
            idempotency_key=f"consultation:{visit_patch.id}",
            title="Initial consult",
            is_required=True,
            initial_status=WorkflowTask.Status.READY,
        )
        self.client.force_authenticate(user=self.receptionist_a_user)
        ok_res = self.client.post(
            reverse("patient-visit-cancel", args=[visit_patch.id]),
            {"reason": "Patient left clinic"},
            format="json",
            **headers_a,
        )
        self.assertEqual(ok_res.status_code, status.HTTP_200_OK, ok_res.data)
        visit_patch.refresh_from_db()
        wf.refresh_from_db()
        task.refresh_from_db()
        self.assertEqual(visit_patch.status, PatientVisit.Status.CANCELLED)
        self.assertEqual(visit_patch.cancellation_reason, "Patient left clinic")
        self.assertIsNotNone(visit_patch.cancelled_at)
        self.assertEqual(wf.status, WorkflowInstance.Status.CANCELLED)
        self.assertEqual(task.status, WorkflowTask.Status.CANCELLED)
        self.assertTrue(
            WorkflowTransition.objects.filter(
                workflow=wf,
                task__isnull=True,
                to_status=WorkflowInstance.Status.CANCELLED,
                reason="Patient left clinic",
            ).exists()
        )

        # Already-cancelled & completed visit rejections
        dup_res = self.client.post(
            reverse("patient-visit-cancel", args=[visit_patch.id]),
            {"reason": "Duplicate cancel"},
            format="json",
            **headers_a,
        )
        self.assertEqual(dup_res.status_code, status.HTTP_400_BAD_REQUEST)

        comp_visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L2-COMP",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.COMPLETED,
        )
        comp_res = self.client.post(
            reverse("patient-visit-cancel", args=[comp_visit.id]),
            {"reason": "Try cancel completed"},
            format="json",
            **headers_a,
        )
        self.assertEqual(comp_res.status_code, status.HTTP_400_BAD_REQUEST)

        # 4. Protected clinical & financial guards
        doc_dept = DoctorDepartment.objects.create(
            hospital=self.hospital_a,
            name="L2 General",
        )
        doctor = Doctor.objects.create(
            hospital=self.hospital_a,
            department=doc_dept,
            first_name="Dr",
            last_name="Guard",
            registration_number="BMDC-L2-001",
            status=Doctor.Status.ACTIVE,
        )

        # Completed consultation guard
        v_cons = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L2-CONS",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        Consultation.objects.create(
            hospital=self.hospital_a,
            doctor=doctor,
            patient_visit=v_cons,
            status=Consultation.Status.COMPLETED,
            completed_at=timezone.now(),
        )
        self.assertEqual(
            self.client.post(
                reverse("patient-visit-cancel", args=[v_cons.id]),
                {"reason": "Blocked by consult"},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        v_cons.refresh_from_db()
        self.assertEqual(v_cons.status, PatientVisit.Status.IN_PROGRESS)

        # Completed medicine sale guard
        v_sale = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L2-SALE",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        cons_sale = Consultation.objects.create(
            hospital=self.hospital_a,
            doctor=doctor,
            patient_visit=v_sale,
            status=Consultation.Status.IN_PROGRESS,
        )
        rx_sale = Prescription.objects.create(
            hospital=self.hospital_a,
            consultation=cons_sale,
        )
        MedicineSale.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            prescription=rx_sale,
            sale_number="SALE-L2-001",
            sale_date=timezone.now(),
            subtotal=Decimal("100.00"),
            discount=Decimal("0.00"),
            total_amount=Decimal("100.00"),
            status=MedicineSale.Status.COMPLETED,
        )
        self.assertEqual(
            self.client.post(
                reverse("patient-visit-cancel", args=[v_sale.id]),
                {"reason": "Blocked by sale"},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Paid / partially-paid invoice guard (under Accounting RLS)
        v_inv = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L2-INV",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        with accounting_rls_context(self.hospital_a.id):
            Invoice.objects.create(
                hospital_id=self.hospital_a.id,
                patient_visit_id=v_inv.id,
                created_by_hospital_user_id=uuid.uuid4(),
                invoice_number="INV-L2-001",
                subtotal=Decimal("500.00"),
                discount=Decimal("0.00"),
                total=Decimal("500.00"),
                amount_paid=Decimal("200.00"),
                status=InvoiceStatus.PARTIALLY_PAID,
                issued_at=timezone.now(),
            )
        self.assertEqual(
            self.client.post(
                reverse("patient-visit-cancel", args=[v_inv.id]),
                {"reason": "Blocked by payment"},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Verified/released diagnostic report guard
        v_rep = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L2-REP",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        order_rep = TestOrder.objects.create(
            hospital_id=self.hospital_a.id,
            patient=self.patient_a,
            patient_visit=v_rep,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        DiagnosticReport.objects.create(
            hospital_id=self.hospital_a.id,
            test_order=order_rep,
            report_number="DR-L2-GUARD",
            summary="Verified result",
            status=DiagnosticReport.Status.VERIFIED,
            verified_at=timezone.now(),
        )
        self.assertEqual(
            self.client.post(
                reverse("patient-visit-cancel", args=[v_rep.id]),
                {"reason": "Blocked by report"},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_l1_patient_visit_delete_disabled(self):
        visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L1-NODEL",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.REGISTERED,
        )
        self.client.force_authenticate(user=self.admin_a_user)
        res = self.client.delete(
            reverse("patient-visit-detail", args=[visit.id]),
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertTrue(PatientVisit.objects.filter(id=visit.id).exists())

    def test_l2_6_patient_visit_cancel_rejects_non_string_reason(self):
        visit = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L26-REASON",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.REGISTERED,
        )
        self.client.force_authenticate(user=self.receptionist_a_user)
        for bad_reason in (123, ["x"], {}, None, "   "):
            res = self.client.post(
                reverse("patient-visit-cancel", args=[visit.id]),
                {"reason": bad_reason},
                format="json",
                HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
            )
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, bad_reason)
            self.assertIn("reason", res.data)
        visit.refresh_from_db()
        self.assertEqual(visit.status, PatientVisit.Status.REGISTERED)

    def test_l3_1_accountant_read_only_visit_access_and_tenant_isolation(self):
        visit_a = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L31-ACC-A",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.REGISTERED,
        )
        visit_b = PatientVisit.objects.create(
            hospital=self.hospital_b,
            patient=self.patient_b,
            visit_number="VIS-L31-ACC-B",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.REGISTERED,
        )

        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        self.client.force_authenticate(user=self.accountant_a_user)

        # Same-hospital read-only access allowed for Accounting initial load
        list_res = self.client.get(reverse("patient-visit-list"), **headers_a)
        self.assertEqual(list_res.status_code, status.HTTP_200_OK, list_res.data)
        returned_ids = [item["id"] for item in (list_res.data.get("results") if isinstance(list_res.data, dict) else list_res.data)]
        self.assertIn(str(visit_a.id), returned_ids)
        self.assertNotIn(str(visit_b.id), returned_ids)

        detail_res = self.client.get(reverse("patient-visit-detail", args=[visit_a.id]), **headers_a)
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK, detail_res.data)

        # Cross-hospital visit read denied
        cross_res = self.client.get(
            reverse("patient-visit-detail", args=[visit_b.id]),
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertIn(cross_res.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))

        # Mutations strictly forbidden (403)
        self.assertEqual(
            self.client.post(
                reverse("patient-visit-list"),
                {
                    "hospital": str(self.hospital_a.id),
                    "patient": str(self.patient_a.id),
                    "visit_type": PatientVisit.VisitType.OPD,
                    "visit_date": timezone.now().isoformat(),
                },
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.patch(
                reverse("patient-visit-detail", args=[visit_a.id]),
                {"notes": "Unauthorized"},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                reverse("patient-visit-checkout", args=[visit_a.id]),
                {"reason": "Unauthorized checkout"},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                reverse("patient-visit-cancel", args=[visit_a.id]),
                {"reason": "Unauthorized cancel"},
                format="json",
                **headers_a,
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Patient clinical list remains strictly forbidden (403)
        self.assertEqual(
            self.client.get(reverse("patient-list"), **headers_a).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_l3_5_patient_and_visit_immutable_hospital_update(self):
        visit_a = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L35-IDOR-A",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.REGISTERED,
        )
        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        self.client.force_authenticate(user=self.receptionist_a_user)

        # 1. Patient PATCH cannot move patient to Hospital B
        pat_res = self.client.patch(
            reverse("patient-detail", args=[self.patient_a.id]),
            {"hospital": str(self.hospital_b.id)},
            format="json",
            **headers_a,
        )
        self.assertEqual(pat_res.status_code, status.HTTP_400_BAD_REQUEST, pat_res.data)
        self.patient_a.refresh_from_db()
        self.assertEqual(self.patient_a.hospital_id, self.hospital_a.id)

        # 2. PatientVisit PATCH cannot move visit to Hospital B (even with Hospital B patient)
        self.client.force_authenticate(user=self.admin_a_user)
        visit_res = self.client.patch(
            reverse("patient-visit-detail", args=[visit_a.id]),
            {"hospital": str(self.hospital_b.id), "patient": str(self.patient_b.id)},
            format="json",
            **headers_a,
        )
        self.assertEqual(visit_res.status_code, status.HTTP_400_BAD_REQUEST, visit_res.data)
        visit_a.refresh_from_db()
        self.assertEqual(visit_a.hospital_id, self.hospital_a.id)
        self.assertEqual(visit_a.patient_id, self.patient_a.id)

        # 3. PatientVisit PATCH cannot swap patient to another hospital's patient
        swap_res = self.client.patch(
            reverse("patient-visit-detail", args=[visit_a.id]),
            {"patient": str(self.patient_b.id)},
            format="json",
            **headers_a,
        )
        self.assertEqual(swap_res.status_code, status.HTTP_400_BAD_REQUEST, swap_res.data)
        visit_a.refresh_from_db()
        self.assertEqual(visit_a.patient_id, self.patient_a.id)

    def test_l3_5_accountant_visit_serializer_hides_pii_and_clinical_notes(self):
        visit_a = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L35-ACC-SAFE",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.REGISTERED,
            chief_complaint="Confidential chest pain",
            notes="Sensitive clinical note",
            cancellation_reason="Private reason",
        )
        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        # Accountant receives minimal billing-safe representation only
        self.client.force_authenticate(user=self.accountant_a_user)
        acc_list = self.client.get(reverse("patient-visit-list"), **headers_a)
        self.assertEqual(acc_list.status_code, status.HTTP_200_OK, acc_list.data)
        acc_items = acc_list.data.get("results") if isinstance(acc_list.data, dict) else acc_list.data
        acc_item = next(item for item in acc_items if item["id"] == str(visit_a.id))
        for forbidden_field in ("patient_details", "chief_complaint", "notes", "cancellation_reason"):
            self.assertNotIn(forbidden_field, acc_item)
        for required_field in ("id", "hospital", "patient", "visit_number", "visit_type", "visit_date", "status"):
            self.assertIn(required_field, acc_item)

        acc_detail = self.client.get(reverse("patient-visit-detail", args=[visit_a.id]), **headers_a)
        self.assertEqual(acc_detail.status_code, status.HTTP_200_OK, acc_detail.data)
        for forbidden_field in ("patient_details", "chief_complaint", "notes", "cancellation_reason"):
            self.assertNotIn(forbidden_field, acc_detail.data)

        # Receptionist still receives full PatientVisitSerializer
        self.client.force_authenticate(user=self.receptionist_a_user)
        rec_detail = self.client.get(reverse("patient-visit-detail", args=[visit_a.id]), **headers_a)
        self.assertEqual(rec_detail.status_code, status.HTTP_200_OK, rec_detail.data)
        self.assertIn("patient_details", rec_detail.data)
        self.assertEqual(rec_detail.data["chief_complaint"], "Confidential chest pain")

    def test_l3_5_patient_history_handles_manual_diagnostic_items(self):
        from apps.diagnostic.models import TestOrder, TestOrderItem

        visit_a = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L35-MANUAL",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        order = TestOrder.objects.create(
            hospital_id=self.hospital_a.id,
            patient=self.patient_a,
            patient_visit=visit_a,
            source_type=TestOrder.SourceType.SELF_REQUEST,
        )
        TestOrderItem.objects.create(
            hospital_id=self.hospital_a.id,
            test_order=order,
            diagnostic_test=None,
            manual_test_name="Special Culture Panel",
            manual_test_details="Outside reference lab",
            price_at_order=None,
        )

        self.client.force_authenticate(user=self.doctor_a_user)
        res = self.client.get(
            reverse("patient-history", args=[self.patient_a.id]),
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        visit_entry = next(v for v in res.data["visits"] if v["id"] == str(visit_a.id))
        items = visit_entry["diagnostic_orders"][0]["items"]
        self.assertEqual(len(items), 1)
        self.assertIsNone(items[0]["diagnostic_test_id"])
        self.assertEqual(items[0]["test_code"], "")
        self.assertEqual(items[0]["test_name"], "Special Culture Panel")
        self.assertEqual(items[0]["manual_test_name"], "Special Culture Panel")
        self.assertIsNone(items[0]["price_at_order"])

    def test_l3_7_cross_hospital_post_role_bypass_blocked(self):
        from apps.core.models import ApprovalStatus, Employee, EmployeeRole, EmploymentStatus

        # Multi-hospital user: DOCTOR in Hospital A, ACCOUNTANT in Hospital B
        dual_user = self.doctor_a_user
        Employee.objects.create(
            user=dual_user,
            hospital=self.hospital_b,
            employee_id="DUAL-ACC-B-L37",
            designation="Accountant",
            role=EmployeeRole.ACCOUNTANT,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        self.client.force_authenticate(user=dual_user)

        # 1. Conflicting header (A) vs body (B) rejected with 400 on Patient and PatientVisit POST
        pat_conflict = self.client.post(
            reverse("patient-list"),
            {
                "hospital": str(self.hospital_b.id),
                "first_name": "Bypass",
                "last_name": "Test",
                "gender": "male",
                "phone": "01799998888",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(pat_conflict.status_code, status.HTTP_400_BAD_REQUEST, pat_conflict.data)

        visit_conflict = self.client.post(
            reverse("patient-visit-list"),
            {
                "hospital": str(self.hospital_b.id),
                "patient": str(self.patient_b.id),
                "visit_type": PatientVisit.VisitType.OPD,
                "visit_date": timezone.now().isoformat(),
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(visit_conflict.status_code, status.HTTP_400_BAD_REQUEST, visit_conflict.data)

        # 2. Matching header (B) + body (B) rejected with 403 because role in B is ACCOUNTANT
        pat_b = self.client.post(
            reverse("patient-list"),
            {
                "hospital": str(self.hospital_b.id),
                "first_name": "Bypass",
                "last_name": "Test",
                "gender": "male",
                "phone": "01799998889",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertEqual(pat_b.status_code, status.HTTP_403_FORBIDDEN, pat_b.data)

        visit_b = self.client.post(
            reverse("patient-visit-list"),
            {
                "hospital": str(self.hospital_b.id),
                "patient": str(self.patient_b.id),
                "visit_type": PatientVisit.VisitType.OPD,
                "visit_date": timezone.now().isoformat(),
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertEqual(visit_b.status_code, status.HTTP_403_FORBIDDEN, visit_b.data)

    def test_l3_7_multi_hospital_accountant_pii_and_search_oracle_blocked(self):
        from apps.core.models import ApprovalStatus, Employee, EmployeeRole, EmploymentStatus

        visit_a = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L37-ORACLE-99",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.REGISTERED,
            chief_complaint="Secret complaint",
            notes="Secret clinical note",
        )
        # Dual-role user: ACCOUNTANT in Hospital A, DOCTOR in Hospital B
        Employee.objects.create(
            user=self.accountant_a_user,
            hospital=self.hospital_b,
            employee_id="DUAL-DOC-B-L37",
            designation="Doctor",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        self.client.force_authenticate(user=self.accountant_a_user)

        # 1. Without X-Hospital-ID, must fail closed to minimal billing-safe serializer
        unscoped_res = self.client.get(reverse("patient-visit-list"))
        self.assertEqual(unscoped_res.status_code, status.HTTP_200_OK, unscoped_res.data)
        items = unscoped_res.data.get("results") if isinstance(unscoped_res.data, dict) else unscoped_res.data
        row_a = next(r for r in items if r["id"] == str(visit_a.id))
        for field in ("patient_details", "chief_complaint", "notes", "cancellation_reason"):
            self.assertNotIn(field, row_a)

        # 2. Search oracle blocked for accountant (?search=phone and ?search=first_name return empty)
        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        by_phone = self.client.get(
            f"{reverse('patient-visit-list')}?search={self.patient_a.phone}",
            **headers_a,
        )
        self.assertEqual(by_phone.status_code, status.HTTP_200_OK, by_phone.data)
        phone_items = by_phone.data.get("results") if isinstance(by_phone.data, dict) else by_phone.data
        self.assertEqual(phone_items, [])

        by_name = self.client.get(
            f"{reverse('patient-visit-list')}?search={self.patient_a.first_name}",
            **headers_a,
        )
        self.assertEqual(by_name.status_code, status.HTTP_200_OK, by_name.data)
        name_items = by_name.data.get("results") if isinstance(by_name.data, dict) else by_name.data
        self.assertEqual(name_items, [])

        # 3. Search by visit_number still works for billing staff
        by_visit_no = self.client.get(
            f"{reverse('patient-visit-list')}?search={visit_a.visit_number}",
            **headers_a,
        )
        self.assertEqual(by_visit_no.status_code, status.HTTP_200_OK, by_visit_no.data)
        vn_items = by_visit_no.data.get("results") if isinstance(by_visit_no.data, dict) else by_visit_no.data
        self.assertEqual([r["id"] for r in vn_items], [str(visit_a.id)])

    def test_l3_7_patient_history_handles_manual_prescription_item(self):
        from apps.clinic.models import Consultation, Prescription, PrescriptionItem
        from apps.doctors.models import Doctor, DoctorDepartment

        dept = DoctorDepartment.objects.create(hospital=self.hospital_a, name="OPD L37")
        doc = Doctor.objects.create(
            hospital=self.hospital_a,
            department=dept,
            doctor_code="DOC-L37-RX",
            first_name="Manual",
            last_name="Doc",
            phone="01711112233",
            consultation_fee="500.00",
        )
        visit_a = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient_a,
            visit_number="VIS-L37-MANRX",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        cons = Consultation.objects.create(
            hospital=self.hospital_a,
            patient_visit=visit_a,
            doctor=doc,
            status=Consultation.Status.COMPLETED,
        )
        rx = Prescription.objects.create(hospital=self.hospital_a, consultation=cons)
        PrescriptionItem.objects.create(
            hospital=self.hospital_a,
            prescription=rx,
            medicine_id=None,
            manual_medicine_name="Compounded Ointment",
            manual_medicine_details="Apply twice daily",
            dosage="thin layer",
            frequency="BD",
            duration_days=5,
            quantity=1,
        )
        self.client.force_authenticate(user=self.doctor_a_user)
        res = self.client.get(
            reverse("patient-history", args=[self.patient_a.id]),
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        visit_entry = next(v for v in res.data["visits"] if v["id"] == str(visit_a.id))
        rx_item = visit_entry["consultations"][0]["prescriptions"][0]["items"][0]
        self.assertIsNone(rx_item["medicine_id"])
        self.assertEqual(rx_item["manual_medicine_name"], "Compounded Ointment")
        self.assertEqual(rx_item["manual_medicine_details"], "Apply twice daily")

    def test_l3_9_quick_register_auto_patient_number_and_walkin_visit_date(self):
        from apps.patients.services import resolve_hospital_local_date

        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        self.client.force_authenticate(user=self.receptionist_a_user)

        # 1. Quick Register omitting patient_number auto-generates unique PAT-YYYYMMDD-NNNN
        today_local = resolve_hospital_local_date(self.hospital_a)
        expected_prefix = f"PAT-{today_local:%Y%m%d}-"
        r1 = self.client.post(
            reverse("patient-list"),
            {
                "hospital": str(self.hospital_a.id),
                "first_name": "AutoOne",
                "last_name": "Synth",
                "gender": "male",
                "phone": "01788880001",
            },
            format="json",
            **headers_a,
        )
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED, r1.data)
        self.assertTrue(r1.data["patient_number"].startswith(expected_prefix), r1.data["patient_number"])

        r2 = self.client.post(
            reverse("patient-list"),
            {
                "hospital": str(self.hospital_a.id),
                "first_name": "AutoTwo",
                "last_name": "Synth",
                "gender": "female",
                "phone": "01788880002",
            },
            format="json",
            **headers_a,
        )
        self.assertEqual(r2.status_code, status.HTTP_201_CREATED, r2.data)
        self.assertNotEqual(r1.data["patient_number"], r2.data["patient_number"])

        # Explicit duplicate patient_number in same hospital still returns 400
        dup = self.client.post(
            reverse("patient-list"),
            {
                "hospital": str(self.hospital_a.id),
                "patient_number": r1.data["patient_number"],
                "first_name": "Dup",
                "last_name": "Synth",
                "gender": "male",
                "phone": "01788880003",
            },
            format="json",
            **headers_a,
        )
        self.assertEqual(dup.status_code, status.HTTP_400_BAD_REQUEST, dup.data)

        # 2. Walk-in Check-in omitting visit_date succeeds using hospital-local date
        w1 = self.client.post(
            reverse("patient-visit-list"),
            {
                "hospital": str(self.hospital_a.id),
                "patient": r1.data["id"],
                "visit_type": PatientVisit.VisitType.OPD,
                "chief_complaint": "Walk-in auto date",
            },
            format="json",
            **headers_a,
        )
        self.assertEqual(w1.status_code, status.HTTP_201_CREATED, w1.data)
        self.assertTrue(
            w1.data["visit_number"].startswith(f"VIS-{today_local:%Y%m%d}-"),
            w1.data["visit_number"],
        )

        # 3. Walk-in Check-in with explicit ISO visit_date also succeeds
        w2 = self.client.post(
            reverse("patient-visit-list"),
            {
                "hospital": str(self.hospital_a.id),
                "patient": r2.data["id"],
                "visit_type": PatientVisit.VisitType.OPD,
                "visit_date": timezone.now().isoformat(),
                "chief_complaint": "Walk-in explicit date",
            },
            format="json",
            **headers_a,
        )
        self.assertEqual(w2.status_code, status.HTTP_201_CREATED, w2.data)

        # 4. Creating a visit with cancelled status remains rejected
        w_bad = self.client.post(
            reverse("patient-visit-list"),
            {
                "hospital": str(self.hospital_a.id),
                "patient": r1.data["id"],
                "visit_type": PatientVisit.VisitType.OPD,
                "status": PatientVisit.Status.CANCELLED,
            },
            format="json",
            **headers_a,
        )
        self.assertEqual(w_bad.status_code, status.HTTP_400_BAD_REQUEST, w_bad.data)

    def test_l4_1_malformed_hospital_uuid_returns_400(self):
        """Malformed X-Hospital-ID or ?hospital= must return 400, never 500."""
        self.client.force_authenticate(user=self.receptionist_a_user)
        for url_name in ("patient-list", "patient-visit-list"):
            url = reverse(url_name)
            r_hdr = self.client.get(url, HTTP_X_HOSPITAL_ID="not-a-uuid")
            self.assertEqual(r_hdr.status_code, status.HTTP_400_BAD_REQUEST, r_hdr.data)
            r_q = self.client.get(f"{url}?hospital=not-a-uuid")
            self.assertEqual(r_q.status_code, status.HTTP_400_BAD_REQUEST, r_q.data)

        su = User.objects.create_superuser(
            email="su.l41.uuid@hms.test",
            password="SuperPassword123!",
            first_name="Super",
            last_name="UUID",
        )
        self.client.force_authenticate(user=su)
        for url_name in ("patient-list", "patient-visit-list"):
            url = reverse(url_name)
            r_su = self.client.get(url, HTTP_X_HOSPITAL_ID="not-a-uuid")
            self.assertEqual(r_su.status_code, status.HTTP_400_BAD_REQUEST, r_su.data)

    def test_p0_2_patient_delete_blocked_by_accounting_invoice(self):
        """P0.2: Deleting a patient with accounting invoices (even without visits) returns 400."""
        from decimal import Decimal
        from django.db import transaction
        from apps.accounting.models import Invoice, InvoiceStatus
        from apps.accounting.rls import accounting_rls_context

        inv_patient = Patient.objects.create(
            hospital=self.hospital_a,
            patient_number="PAT-P02-INV",
            first_name="Invoiced",
            last_name="Only",
            phone="01711119901",
            gender=Patient.Gender.MALE,
        )
        free_patient = Patient.objects.create(
            hospital=self.hospital_a,
            patient_number="PAT-P02-FREE",
            first_name="Free",
            last_name="Patient",
            phone="01711119902",
            gender=Patient.Gender.FEMALE,
        )

        with transaction.atomic():
            with accounting_rls_context(self.hospital_a.id):
                Invoice.objects.create(
                    hospital_id=self.hospital_a.id,
                    patient_id=inv_patient.id,
                    created_by_hospital_user_id=uuid.uuid4(),
                    invoice_number="INV-P02-PAT",
                    subtotal=Decimal("250.00"),
                    discount=Decimal("0.00"),
                    total=Decimal("250.00"),
                    amount_paid=Decimal("0.00"),
                    status=InvoiceStatus.ISSUED,
                    issued_at=timezone.now(),
                )

        self.client.force_authenticate(user=self.admin_a_user)
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        blocked = self.client.delete(reverse("patient-detail", args=[inv_patient.id]), **headers)
        self.assertEqual(blocked.status_code, status.HTTP_400_BAD_REQUEST, blocked.data)
        self.assertIn("invoices", str(blocked.data).lower())
        self.assertTrue(Patient.objects.filter(id=inv_patient.id).exists())

        ok = self.client.delete(reverse("patient-detail", args=[free_patient.id]), **headers)
        self.assertEqual(ok.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Patient.objects.filter(id=free_patient.id).exists())
