import uuid
import datetime
from django.test import TestCase
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model

from apps.hospitals.models import Hospital
from apps.doctors.models import DoctorDepartment, DoctorSpecialization, Doctor
from apps.core.models import (
    Employee,
    EmployeeRole,
    EmploymentStatus,
    ApprovalStatus,
)

User = get_user_model()


class DoctorEmployeeIntegrationTests(TestCase):
    """
    Tests for Doctor-Employee integration:
    1. Unlinked Doctor records remain valid.
    2. Valid Doctor-Employee linkage succeeds (same hospital, role=doctor, approved, active).
    3. Cross-hospital Doctor-Employee linkage rejected.
    4. Non-doctor employee role rejected.
    5. Pending/unapproved employee rejected.
    6. Suspended/inactive employee rejected.
    7. OneToOne uniqueness enforced (two doctors cannot link to same employee).
    """

    @classmethod
    def setUpTestData(cls):
        # Setup Hospital A
        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-DOC-A",
            name="Alpha Medical Center",
            address="Dhaka, Bangladesh",
            phone="01711111111",
            email="alpha@example.com",
        )
        # Setup Hospital B
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-DOC-B",
            name="Beta Medical Center",
            address="Chittagong, Bangladesh",
            phone="01722222222",
            email="beta@example.com",
        )

        # Department in Hospital A
        cls.dept_cardio_a = DoctorDepartment.objects.create(
            hospital=cls.hospital_a,
            name="Cardiology",
        )
        cls.spec_cardio_a = DoctorSpecialization.objects.create(
            hospital=cls.hospital_a,
            department=cls.dept_cardio_a,
            name="Interventional Cardiology",
        )

        # Department in Hospital B
        cls.dept_cardio_b = DoctorDepartment.objects.create(
            hospital=cls.hospital_b,
            name="Cardiology B",
        )

        # User and Doctor Employee in Hospital A
        cls.user_doc_a = User.objects.create_user(
            email="doctor.alpha@example.com",
            phone="+8801700000010",
            password="DocPassword123!",
            first_name="Tariq",
            last_name="Ahmed",
        )
        cls.emp_doc_a = Employee.objects.create(
            user=cls.user_doc_a,
            hospital=cls.hospital_a,
            employee_id="EMP-DOC-A01",
            designation="Consultant Cardiologist",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # User and Doctor Employee in Hospital B
        cls.user_doc_b = User.objects.create_user(
            email="doctor.beta@example.com",
            phone="+8801700000020",
            password="DocPassword123!",
            first_name="Bilal",
            last_name="Hasan",
        )
        cls.emp_doc_b = Employee.objects.create(
            user=cls.user_doc_b,
            hospital=cls.hospital_b,
            employee_id="EMP-DOC-B01",
            designation="Consultant",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # Nurse Employee in Hospital A
        cls.user_nurse_a = User.objects.create_user(
            email="nurse.alpha@example.com",
            phone="+8801700000030",
            password="NursePassword123!",
        )
        cls.emp_nurse_a = Employee.objects.create(
            user=cls.user_nurse_a,
            hospital=cls.hospital_a,
            employee_id="EMP-NUR-A01",
            designation="Staff Nurse",
            role=EmployeeRole.NURSE,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

    def test_unlinked_doctor_record_remains_valid(self):
        """Doctor record without an employee link is perfectly valid (nullable OneToOne)."""
        doctor = Doctor(
            hospital=self.hospital_a,
            department=self.dept_cardio_a,
            specialization=self.spec_cardio_a,
            doctor_code="DOC-UNLINKED-01",
            first_name="Standalone",
            last_name="Doctor",
            gender="male",
            phone="+8801711112222",
            employee=None,
        )
        doctor.full_clean()
        doctor.save()
        self.assertIsNotNone(doctor.id)
        self.assertIsNone(doctor.employee)

    def test_valid_doctor_employee_linkage_succeeds(self):
        """Linking approved, active doctor employee of same hospital passes full_clean()."""
        doctor = Doctor(
            hospital=self.hospital_a,
            department=self.dept_cardio_a,
            specialization=self.spec_cardio_a,
            doctor_code="DOC-LINKED-01",
            first_name="Tariq",
            last_name="Ahmed",
            gender="male",
            phone="+8801700000010",
            employee=self.emp_doc_a,
        )
        doctor.full_clean()
        doctor.save()
        self.assertEqual(doctor.employee, self.emp_doc_a)
        self.assertEqual(self.emp_doc_a.doctor_profile, doctor)

    def test_cross_hospital_doctor_employee_linkage_rejected(self):
        """Doctor in Hospital A cannot be linked to Employee of Hospital B."""
        doctor = Doctor(
            hospital=self.hospital_a,
            department=self.dept_cardio_a,
            specialization=self.spec_cardio_a,
            doctor_code="DOC-CROSS-01",
            first_name="Cross",
            last_name="Tenant",
            gender="male",
            phone="+8801733334444",
            employee=self.emp_doc_b,  # Belongs to hospital_b!
        )
        with self.assertRaises(ValidationError) as ctx:
            doctor.full_clean()
        self.assertIn("employee", ctx.exception.message_dict)
        self.assertIn("same hospital", str(ctx.exception.message_dict["employee"]))

    def test_non_doctor_role_employee_linkage_rejected(self):
        """Linking an employee with role != doctor (e.g., nurse) is rejected."""
        doctor = Doctor(
            hospital=self.hospital_a,
            department=self.dept_cardio_a,
            specialization=self.spec_cardio_a,
            doctor_code="DOC-NURSE-LINK",
            first_name="Wrong",
            last_name="Role",
            gender="female",
            phone="+8801755556666",
            employee=self.emp_nurse_a,  # Role is NURSE
        )
        with self.assertRaises(ValidationError) as ctx:
            doctor.full_clean()
        self.assertIn("employee", ctx.exception.message_dict)
        self.assertIn("doctor role", str(ctx.exception.message_dict["employee"]))

    def test_unapproved_employee_linkage_rejected(self):
        """Linking a pending employee is rejected."""
        pending_user = User.objects.create_user(
            email="pending.doc@example.com",
            phone="+8801799990001",
            password="DocPassword123!",
        )
        pending_emp = Employee.objects.create(
            user=pending_user,
            hospital=self.hospital_a,
            employee_id="EMP-DOC-PEND",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.PENDING,
            employment_status=EmploymentStatus.ACTIVE,
        )

        doctor = Doctor(
            hospital=self.hospital_a,
            department=self.dept_cardio_a,
            doctor_code="DOC-PEND-LINK",
            first_name="Pending",
            gender="male",
            phone="+8801799990001",
            employee=pending_emp,
        )
        with self.assertRaises(ValidationError) as ctx:
            doctor.full_clean()
        self.assertIn("employee", ctx.exception.message_dict)
        self.assertIn("approved", str(ctx.exception.message_dict["employee"]))

    def test_inactive_employee_linkage_rejected(self):
        """Linking a suspended/inactive employee is rejected."""
        suspended_user = User.objects.create_user(
            email="suspended.doc@example.com",
            phone="+8801799990002",
            password="DocPassword123!",
        )
        suspended_emp = Employee.objects.create(
            user=suspended_user,
            hospital=self.hospital_a,
            employee_id="EMP-DOC-SUS",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.SUSPENDED,
        )

        doctor = Doctor(
            hospital=self.hospital_a,
            department=self.dept_cardio_a,
            doctor_code="DOC-SUS-LINK",
            first_name="Suspended",
            gender="male",
            phone="+8801799990002",
            employee=suspended_emp,
        )
        with self.assertRaises(ValidationError) as ctx:
            doctor.full_clean()
        self.assertIn("employee", ctx.exception.message_dict)
        self.assertIn("active", str(ctx.exception.message_dict["employee"]))


# =============================================================================
# DOCTOR API SECURITY TESTS
# =============================================================================

from rest_framework import status as drf_status
from rest_framework.test import APIClient


class DoctorAPISecurityTests(TestCase):
    """
    API-level security and tenant isolation tests for the Doctor ViewSet.

    Covers:
    - Anonymous access denied (all actions).
    - Staff can only read doctors from their own hospital.
    - Staff cannot read doctors from another hospital via header spoof.
    - Staff cannot perform create/update/delete.
    - Hospital Admin can perform full CRUD within their hospital.
    - Hospital Admin cannot access another hospital's doctors.
    - Missing or invalid X-Hospital-ID is rejected.
    - Inactive / unapproved employee is denied.
    - Client-supplied hospital in body cannot change the assigned tenant.
    - Platform superuser with valid header has full access.
    - Platform superuser without header is denied.
    """

    BASE_URL = "/api/doctors/"

    @classmethod
    def setUpTestData(cls):
        # ---- Hospitals -------------------------------------------------------
        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-DRA-001",
            name="Alpha Hospital",
            address="1 Alpha Street",
            phone="+8801700000001",
            email="alpha@hospital.com",
            status="active",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-DRB-002",
            name="Beta Hospital",
            address="2 Beta Street",
            phone="+8801700000002",
            email="beta@hospital.com",
            status="active",
        )

        # ---- Doctor departments & specializations ----------------------------
        cls.dept_a = DoctorDepartment.objects.create(
            hospital=cls.hospital_a,
            name="Cardiology",
        )
        cls.dept_b = DoctorDepartment.objects.create(
            hospital=cls.hospital_b,
            name="Neurology",
        )
        cls.spec_a = DoctorSpecialization.objects.create(
            hospital=cls.hospital_a,
            department=cls.dept_a,
            name="Interventional Cardiology",
        )

        # ---- Hospital Admin A ------------------------------------------------
        cls.user_admin_a = User.objects.create_user(
            email="admin.a@alpha.com",
            phone="+8801711111001",
            password="AdminPass123!",
        )
        cls.emp_admin_a = Employee.objects.create(
            user=cls.user_admin_a,
            hospital=cls.hospital_a,
            employee_id="EMP-ADM-A01",
            designation="Administrator",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # ---- Hospital Admin B ------------------------------------------------
        cls.user_admin_b = User.objects.create_user(
            email="admin.b@beta.com",
            phone="+8801711111002",
            password="AdminPass123!",
        )
        cls.emp_admin_b = Employee.objects.create(
            user=cls.user_admin_b,
            hospital=cls.hospital_b,
            employee_id="EMP-ADM-B01",
            designation="Administrator",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # ---- Staff (nurse) in Hospital A ------------------------------------
        cls.user_staff_a = User.objects.create_user(
            email="nurse.a@alpha.com",
            phone="+8801711111003",
            password="StaffPass123!",
        )
        cls.emp_staff_a = Employee.objects.create(
            user=cls.user_staff_a,
            hospital=cls.hospital_a,
            employee_id="EMP-NRS-A01",
            designation="Staff Nurse",
            role=EmployeeRole.NURSE,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # ---- Inactive employee in Hospital A --------------------------------
        cls.user_inactive_a = User.objects.create_user(
            email="inactive.a@alpha.com",
            phone="+8801711111004",
            password="InactivePass123!",
        )
        cls.emp_inactive_a = Employee.objects.create(
            user=cls.user_inactive_a,
            hospital=cls.hospital_a,
            employee_id="EMP-INA-A01",
            designation="Old Staff",
            role=EmployeeRole.NURSE,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.SUSPENDED,
        )

        # ---- Pending (unapproved) employee in Hospital A --------------------
        cls.user_pending_a = User.objects.create_user(
            email="pending.a@alpha.com",
            phone="+8801711111005",
            password="PendingPass123!",
        )
        cls.emp_pending_a = Employee.objects.create(
            user=cls.user_pending_a,
            hospital=cls.hospital_a,
            employee_id="EMP-PND-A01",
            designation="Pending Nurse",
            role=EmployeeRole.NURSE,
            approval_status=ApprovalStatus.PENDING,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # ---- Platform superuser ---------------------------------------------
        cls.superuser = User.objects.create_superuser(
            email="superadmin@hms.com",
            password="SuperPass123!",
        )

        # ---- A doctor record in Hospital A ---------------------------------
        cls.doctor_a = Doctor.objects.create(
            hospital=cls.hospital_a,
            department=cls.dept_a,
            specialization=cls.spec_a,
            doctor_code="DR-A-001",
            first_name="Tariq",
            last_name="Ahmed",
            gender="male",
            phone="+8801722221001",
        )

        # ---- A doctor record in Hospital B ---------------------------------
        cls.doctor_b = Doctor.objects.create(
            hospital=cls.hospital_b,
            department=cls.dept_b,
            doctor_code="DR-B-001",
            first_name="Bilal",
            last_name="Hasan",
            gender="male",
            phone="+8801722221002",
        )

    def setUp(self):
        self.client = APIClient()

    # =========================================================================
    # 1. Anonymous access
    # =========================================================================

    def test_anonymous_list_denied(self):
        """Unauthenticated GET /api/doctors/ → 403."""
        res = self.client.get(
            self.BASE_URL,
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_403_FORBIDDEN)

    def test_anonymous_retrieve_denied(self):
        """Unauthenticated GET /api/doctors/{id}/ → 403."""
        res = self.client.get(
            f"{self.BASE_URL}{self.doctor_a.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_403_FORBIDDEN)

    def test_anonymous_create_denied(self):
        """Unauthenticated POST /api/doctors/ → 403."""
        res = self.client.post(
            self.BASE_URL,
            {"doctor_code": "DR-X-999"},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_403_FORBIDDEN)

    # =========================================================================
    # 2. Missing / invalid tenant header
    # =========================================================================

    def test_authenticated_missing_header_denied(self):
        """
        Authenticated staff with no X-Hospital-ID → 403.
        The permission must require a valid hospital context.
        """
        self.client.force_login(self.user_staff_a)
        res = self.client.get(self.BASE_URL)
        self.assertEqual(res.status_code, drf_status.HTTP_403_FORBIDDEN)

    def test_authenticated_invalid_uuid_header_denied(self):
        """Non-UUID X-Hospital-ID → 403."""
        self.client.force_login(self.user_staff_a)
        res = self.client.get(self.BASE_URL, HTTP_X_HOSPITAL_ID="NOT-A-UUID")
        self.assertEqual(res.status_code, drf_status.HTTP_403_FORBIDDEN)

    # =========================================================================
    # 3. Inactive / unapproved employee
    # =========================================================================

    def test_inactive_employee_denied(self):
        """Suspended employee cannot list doctors."""
        self.client.force_login(self.user_inactive_a)
        res = self.client.get(
            self.BASE_URL,
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_403_FORBIDDEN)

    def test_pending_employee_denied(self):
        """Pending (unapproved) employee cannot list doctors."""
        self.client.force_login(self.user_pending_a)
        res = self.client.get(
            self.BASE_URL,
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_403_FORBIDDEN)

    # =========================================================================
    # 4. Staff read-only within own hospital
    # =========================================================================

    def test_staff_can_list_own_hospital_doctors(self):
        """Active, approved staff in Hospital A can list Hospital A doctors."""
        self.client.force_login(self.user_staff_a)
        res = self.client.get(
            self.BASE_URL,
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_200_OK)
        ids = [str(d["id"]) for d in (res.data.get("results", res.data) if isinstance(res.data, dict) else res.data)]
        self.assertIn(str(self.doctor_a.id), ids)
        # Must NOT see Hospital B doctors
        self.assertNotIn(str(self.doctor_b.id), ids)

    def test_non_admin_cannot_request_inactive_doctor_profiles(self):
        self.client.force_login(self.user_staff_a)
        response = self.client.get(
            f"{self.BASE_URL}?include_inactive=true",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(response.status_code, drf_status.HTTP_403_FORBIDDEN)

    def test_staff_can_retrieve_own_hospital_doctor(self):
        """Staff can retrieve a doctor from their own hospital."""
        self.client.force_login(self.user_staff_a)
        res = self.client.get(
            f"{self.BASE_URL}{self.doctor_a.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_200_OK)
        self.assertEqual(str(res.data["id"]), str(self.doctor_a.id))

    # =========================================================================
    # 5. Cross-hospital header spoofing — list
    # =========================================================================

    def test_staff_cannot_list_other_hospital_via_header_spoof(self):
        """
        Hospital A staff sends Hospital B's ID in X-Hospital-ID.
        They have no Employee record in Hospital B → 403.
        """
        self.client.force_login(self.user_staff_a)
        res = self.client.get(
            self.BASE_URL,
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_403_FORBIDDEN)

    def test_admin_a_cannot_list_hospital_b_via_header_spoof(self):
        """Hospital A Admin sends Hospital B's ID → 403."""
        self.client.force_login(self.user_admin_a)
        res = self.client.get(
            self.BASE_URL,
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_403_FORBIDDEN)

    # =========================================================================
    # 6. Cross-hospital retrieve / update / delete
    # =========================================================================

    def test_staff_cannot_retrieve_other_hospital_doctor(self):
        """
        Hospital A staff uses Hospital A's header but tries to retrieve
        Hospital B's doctor PK → 404 (not in A's queryset).
        """
        self.client.force_login(self.user_staff_a)
        res = self.client.get(
            f"{self.BASE_URL}{self.doctor_b.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        # doctor_b is filtered out of Hospital A's queryset → 404
        self.assertEqual(res.status_code, drf_status.HTTP_404_NOT_FOUND)

    def test_admin_a_cannot_delete_hospital_b_doctor(self):
        """Hospital A Admin cannot delete a Hospital B doctor."""
        self.client.force_login(self.user_admin_a)
        res = self.client.delete(
            f"{self.BASE_URL}{self.doctor_b.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_404_NOT_FOUND)

    # =========================================================================
    # 7. Staff cannot perform write operations
    # =========================================================================

    def test_staff_cannot_create_doctor(self):
        """Non-admin staff cannot create a doctor (403)."""
        self.client.force_login(self.user_staff_a)
        payload = {
            "department": str(self.dept_a.id),
            "doctor_code": "DR-A-STAFF-CREATE",
            "first_name": "Staff",
            "last_name": "Created",
            "gender": "male",
            "phone": "+8801799990099",
        }
        res = self.client.post(
            self.BASE_URL,
            payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_403_FORBIDDEN)

    def test_staff_cannot_update_doctor(self):
        """Non-admin staff cannot PATCH a doctor (403)."""
        self.client.force_login(self.user_staff_a)
        res = self.client.patch(
            f"{self.BASE_URL}{self.doctor_a.id}/",
            {"first_name": "Hacked"},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_403_FORBIDDEN)

    def test_staff_cannot_delete_doctor(self):
        """Non-admin staff cannot DELETE a doctor (403)."""
        self.client.force_login(self.user_staff_a)
        res = self.client.delete(
            f"{self.BASE_URL}{self.doctor_a.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_403_FORBIDDEN)

    # =========================================================================
    # 8. Hospital Admin full CRUD in own hospital
    # =========================================================================

    def test_admin_can_list_own_hospital_doctors(self):
        """Hospital Admin A can list Hospital A doctors."""
        self.client.force_login(self.user_admin_a)
        res = self.client.get(
            self.BASE_URL,
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_200_OK)

    def test_admin_can_create_doctor(self):
        """Hospital Admin A can create a doctor in Hospital A."""
        self.client.force_login(self.user_admin_a)
        payload = {
            "department": str(self.dept_a.id),
            "specialization": None,
            "employee": None,
            "doctor_code": "DR-A-NEW-001",
            "first_name": "New",
            "last_name": "Doctor",
            "gender": "female",
            "phone": "+8801799880001",
            "employment_type": "full_time",
            "consultation_fee": "500.00",
            "follow_up_fee": "200.00",
            "experience_years": 3,
            "status": "active",
        }
        res = self.client.post(
            self.BASE_URL,
            payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_201_CREATED, msg=str(res.data))
        self.assertEqual(res.data["first_name"], "New")
        # hospital must be set to Hospital A, NOT from client payload
        created = Doctor.objects.get(doctor_code="DR-A-NEW-001")
        self.assertEqual(created.hospital_id, self.hospital_a.id)

    def test_admin_can_patch_own_doctor(self):
        """Hospital Admin A can PATCH a doctor in Hospital A."""
        self.client.force_login(self.user_admin_a)
        res = self.client.patch(
            f"{self.BASE_URL}{self.doctor_a.id}/",
            {"first_name": "Tariq-Updated"},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_200_OK)
        self.doctor_a.refresh_from_db()
        self.assertEqual(self.doctor_a.first_name, "Tariq-Updated")
        # Restore for other tests
        self.doctor_a.first_name = "Tariq"
        self.doctor_a.save()

    def test_admin_can_delete_own_doctor(self):
        """Hospital Admin A can DELETE a doctor in Hospital A."""
        self.client.force_login(self.user_admin_a)
        # Create a disposable doctor
        disposable = Doctor.objects.create(
            hospital=self.hospital_a,
            department=self.dept_a,
            doctor_code="DR-A-DEL-001",
            first_name="Delete",
            last_name="Me",
            gender="male",
            phone="+8801799880002",
        )
        res = self.client.delete(
            f"{self.BASE_URL}{disposable.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_204_NO_CONTENT)
        self.assertFalse(Doctor.objects.filter(id=disposable.id).exists())

    # =========================================================================
    # 9. Client-supplied hospital in body cannot change the assigned tenant
    # =========================================================================

    def test_client_body_hospital_id_ignored_on_create(self):
        """
        Even if the client sends Hospital B's ID in the body, the doctor
        must be created in Hospital A (the header-verified tenant).
        """
        self.client.force_login(self.user_admin_a)
        payload = {
            "hospital": str(self.hospital_b.id),  # attacker tries to override
            "department": str(self.dept_a.id),
            "doctor_code": "DR-A-BODY-INJECT",
            "first_name": "Injected",
            "last_name": "Tenant",
            "gender": "male",
            "phone": "+8801799880003",
            "status": "active",
        }
        res = self.client.post(
            self.BASE_URL,
            payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        # Department belongs to Hospital A, so creation should succeed
        # but the hospital must be Hospital A, not B.
        if res.status_code == drf_status.HTTP_201_CREATED:
            created = Doctor.objects.get(doctor_code="DR-A-BODY-INJECT")
            self.assertEqual(
                created.hospital_id,
                self.hospital_a.id,
                "Hospital must be set from the verified tenant, not the request body.",
            )
        else:
            # Also acceptable if the serializer rejects the department mismatch
            self.assertIn(res.status_code, [
                drf_status.HTTP_400_BAD_REQUEST,
                drf_status.HTTP_403_FORBIDDEN,
            ])

    # =========================================================================
    # 10. Platform superuser
    # =========================================================================

    def test_superuser_with_valid_header_can_list(self):
        """Superuser with valid X-Hospital-ID can list doctors."""
        self.client.force_login(self.superuser)
        res = self.client.get(
            self.BASE_URL,
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_200_OK)

    def test_superuser_without_header_denied(self):
        """
        Superuser without X-Hospital-ID is denied — the permission requires
        a valid hospital context even for superusers on the Doctor API.
        """
        self.client.force_login(self.superuser)
        res = self.client.get(self.BASE_URL)
        self.assertEqual(res.status_code, drf_status.HTTP_403_FORBIDDEN)

    def test_superuser_can_retrieve_any_hospital_doctor(self):
        """Superuser can retrieve doctors from any hospital using the header."""
        self.client.force_login(self.superuser)
        res = self.client.get(
            f"{self.BASE_URL}{self.doctor_b.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_200_OK)
        self.assertEqual(str(res.data["id"]), str(self.doctor_b.id))

    def test_p0_4_admin_detail_actions_include_inactive_doctor_automatically(self):
        """
        P0.4: Hospital Admins can retrieve and PATCH inactive doctors without
        ?include_inactive=true, while list still excludes inactive doctors by default
        and non-admin staff cannot access inactive doctor detail.
        """
        inactive_doc = Doctor.objects.create(
            hospital=self.hospital_a,
            department=self.dept_a,
            doctor_code="DOC-P04-INACT",
            first_name="Inactive",
            last_name="Doctor",
            gender="male",
            phone="+8801755000100",
            status=Doctor.Status.INACTIVE,
        )
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        self.client.force_login(self.user_admin_a)
        # Detail retrieve works without ?include_inactive=true
        get_res = self.client.get(f"{self.BASE_URL}{inactive_doc.id}/", **headers)
        self.assertEqual(get_res.status_code, drf_status.HTTP_200_OK, get_res.data)

        # Detail PATCH works without ?include_inactive=true
        patch_res = self.client.patch(
            f"{self.BASE_URL}{inactive_doc.id}/",
            {"first_name": "InactiveUpdated"},
            format="json",
            **headers,
        )
        self.assertEqual(patch_res.status_code, drf_status.HTTP_200_OK, patch_res.data)
        inactive_doc.refresh_from_db()
        self.assertEqual(inactive_doc.first_name, "InactiveUpdated")

        # Default list still hides inactive doctors
        list_res = self.client.get(self.BASE_URL, **headers)
        self.assertEqual(list_res.status_code, drf_status.HTTP_200_OK)
        rows = list_res.data.get("results", list_res.data) if isinstance(list_res.data, dict) else list_res.data
        self.assertNotIn(str(inactive_doc.id), [str(d["id"]) for d in rows])

        # Non-admin staff still cannot retrieve inactive doctor detail
        self.client.force_login(self.user_staff_a)
        staff_get = self.client.get(f"{self.BASE_URL}{inactive_doc.id}/", **headers)
        self.assertEqual(staff_get.status_code, drf_status.HTTP_404_NOT_FOUND)


class StaffToDoctorProfileAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from apps.core.models import Department, DepartmentType

        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-DOC-FLOW-A",
            name="Doctor Flow Hospital A",
            address="Dhaka",
            phone="01712345001",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-DOC-FLOW-B",
            name="Doctor Flow Hospital B",
            address="Sylhet",
            phone="01712345002",
        )
        cls.department_a = DoctorDepartment.objects.create(
            hospital=cls.hospital_a, name="General Medicine"
        )
        cls.department_b = DoctorDepartment.objects.create(
            hospital=cls.hospital_b, name="Cardiology"
        )
        cls.admin_user = User.objects.create_user(
            email="doctor-flow-admin@example.com", password="AdminPass123!"
        )
        Employee.objects.create(
            user=cls.admin_user,
            hospital=cls.hospital_a,
            employee_id="DOC-FLOW-ADMIN",
            designation="Administrator",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.other_admin_user = User.objects.create_user(
            email="doctor-flow-admin-b@example.com", password="AdminPass123!"
        )
        Employee.objects.create(
            user=cls.other_admin_user,
            hospital=cls.hospital_b,
            employee_id="DOC-FLOW-ADMIN-B",
            designation="Administrator",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

    def setUp(self):
        self.client = APIClient()
        self.client.force_login(self.admin_user)
        self.headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

    def create_employee(self, *, role=EmployeeRole.DOCTOR,
                        approval=ApprovalStatus.APPROVED,
                        employment=EmploymentStatus.ACTIVE,
                        hospital=None, suffix="1"):
        hospital = hospital or self.hospital_a
        user = User.objects.create_user(
            email=f"doctor-flow-{suffix}-{uuid.uuid4().hex[:6]}@example.com",
            password="DoctorPass123!",
        )
        return Employee.objects.create(
            user=user,
            hospital=hospital,
            employee_id=f"DOC-FLOW-{suffix}-{uuid.uuid4().hex[:6]}",
            designation="Consultant",
            role=role,
            approval_status=approval,
            employment_status=employment,
        )

    def doctor_payload(self, employee, department=None, **overrides):
        payload = {
            "employee": str(employee.id),
            "department": str((department or self.department_a).id),
            "doctor_code": f"DOC-{uuid.uuid4().hex[:8]}",
            "first_name": employee.user.first_name or "New",
            "last_name": employee.user.last_name or "Doctor",
            "gender": "female",
            "phone": "+8801700001234",
        }
        payload.update(overrides)
        return payload

    def test_eligible_employee_can_receive_doctor_profile_and_see_it_in_hospital_list(self):
        employee = self.create_employee()
        response = self.client.post(
            "/api/doctors/", self.doctor_payload(employee), format="json", **self.headers
        )
        self.assertEqual(response.status_code, drf_status.HTTP_201_CREATED, response.data)
        doctor = Doctor.objects.get(employee=employee)
        self.assertEqual(str(response.data["id"]), str(doctor.id))
        self.assertEqual(doctor.hospital_id, self.hospital_a.id)
        self.assertEqual(doctor.department_id, self.department_a.id)
        self.assertEqual(doctor.status, Doctor.Status.ACTIVE)

        listed = self.client.get("/api/doctors/", **self.headers)
        self.assertEqual(listed.status_code, drf_status.HTTP_200_OK)
        self.assertIn(str(doctor.id), {str(row["id"]) for row in listed.data})

        departments = self.client.get("/api/doctor-departments/", **self.headers)
        self.assertEqual(departments.status_code, drf_status.HTTP_200_OK)
        self.assertIn(str(self.department_a.id), {str(row["id"]) for row in departments.data})

    def test_staff_onboarding_then_doctor_profile_setup_is_two_step_and_linked(self):
        onboarded = self.client.post(
            "/api/employees/onboard/",
            {
                "first_name": "Rina",
                "last_name": "Sultana",
                "email": "doctor-flow-two-step@example.com",
                "phone": "+8801700001255",
                "password": "StrongStaffPassword123!",
                "employee_id": "DOC-FLOW-TWO-STEP",
                "designation": "Consultant",
                "role": EmployeeRole.DOCTOR,
                "auto_approve": True,
            },
            format="json",
            **self.headers,
        )
        self.assertEqual(onboarded.status_code, drf_status.HTTP_201_CREATED, onboarded.data)
        employee = Employee.objects.get(pk=onboarded.data["employee"]["id"])
        self.assertFalse(Doctor.objects.filter(employee=employee).exists())

        response = self.client.post(
            "/api/doctors/",
            self.doctor_payload(employee, first_name="Rina", last_name="Sultana"),
            format="json",
            **self.headers,
        )
        self.assertEqual(response.status_code, drf_status.HTTP_201_CREATED, response.data)
        self.assertEqual(Doctor.objects.get(employee=employee).hospital_id, self.hospital_a.id)

    def test_non_doctor_employee_cannot_receive_doctor_profile(self):
        employee = self.create_employee(role=EmployeeRole.NURSE, suffix="nurse")
        response = self.client.post(
            "/api/doctors/", self.doctor_payload(employee), format="json", **self.headers
        )
        self.assertEqual(response.status_code, drf_status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Doctor.objects.filter(employee=employee).exists())

    def test_pending_or_inactive_doctor_employee_cannot_receive_profile(self):
        cases = [
            (ApprovalStatus.PENDING, EmploymentStatus.ACTIVE, "pending"),
            (ApprovalStatus.APPROVED, EmploymentStatus.SUSPENDED, "inactive"),
        ]
        for approval, employment, suffix in cases:
            with self.subTest(suffix=suffix):
                employee = self.create_employee(
                    approval=approval, employment=employment, suffix=suffix
                )
                response = self.client.post(
                    "/api/doctors/", self.doctor_payload(employee),
                    format="json", **self.headers
                )
                self.assertEqual(response.status_code, drf_status.HTTP_400_BAD_REQUEST)
                self.assertFalse(Doctor.objects.filter(employee=employee).exists())

    def test_cross_hospital_employee_and_department_are_rejected(self):
        employee_b = self.create_employee(hospital=self.hospital_b, suffix="hospital-b")
        response = self.client.post(
            "/api/doctors/", self.doctor_payload(employee_b), format="json", **self.headers
        )
        self.assertEqual(response.status_code, drf_status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Doctor.objects.filter(employee=employee_b).exists())

        employee_a = self.create_employee(suffix="hospital-a")
        response = self.client.post(
            "/api/doctors/",
            self.doctor_payload(employee_a, department=self.department_b),
            format="json",
            **self.headers,
        )
        self.assertEqual(response.status_code, drf_status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Doctor.objects.filter(employee=employee_a).exists())

        inactive_department = DoctorDepartment.objects.create(
            hospital=self.hospital_a,
            name="Inactive Department",
            is_active=False,
        )
        employee_inactive_department = self.create_employee(suffix="inactive-dept")
        response = self.client.post(
            "/api/doctors/",
            self.doctor_payload(employee_inactive_department, department=inactive_department),
            format="json",
            **self.headers,
        )
        self.assertEqual(response.status_code, drf_status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Doctor.objects.filter(employee=employee_inactive_department).exists())

    def test_employee_cannot_receive_duplicate_doctor_profile(self):
        employee = self.create_employee(suffix="duplicate")
        doctor = Doctor.objects.create(
            hospital=self.hospital_a,
            department=self.department_a,
            employee=employee,
            doctor_code="DOC-DUPLICATE-1",
            first_name="Existing",
            gender="male",
            phone="+8801700001200",
        )
        response = self.client.post(
            "/api/doctors/", self.doctor_payload(employee), format="json", **self.headers
        )
        self.assertEqual(response.status_code, drf_status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Doctor.objects.filter(employee=employee).count(), 1)
        self.assertEqual(str(doctor.employee_id), str(employee.id))

    def test_inactive_doctors_are_excluded_by_default_but_admin_can_request_them(self):
        inactive = Doctor.objects.create(
            hospital=self.hospital_a,
            department=self.department_a,
            doctor_code="DOC-INACTIVE-1",
            first_name="Inactive",
            gender="male",
            phone="+8801700001299",
            status=Doctor.Status.INACTIVE,
        )
        active = Doctor.objects.create(
            hospital=self.hospital_a,
            department=self.department_a,
            doctor_code="DOC-ACTIVE-1",
            first_name="Active",
            gender="female",
            phone="+8801700001298",
        )

        response = self.client.get("/api/doctors/", **self.headers)
        self.assertEqual(response.status_code, drf_status.HTTP_200_OK)
        listed_ids = {str(row["id"]) for row in response.data}
        self.assertIn(str(active.id), listed_ids)
        self.assertNotIn(str(inactive.id), listed_ids)

        admin_response = self.client.get(
            "/api/doctors/?include_inactive=true", **self.headers
        )
        self.assertEqual(admin_response.status_code, drf_status.HTTP_200_OK)
        self.assertIn(str(inactive.id), {str(row["id"]) for row in admin_response.data})

    def test_other_hospital_cannot_list_created_doctor_or_department(self):
        employee = self.create_employee(suffix="tenant-list")
        created = self.client.post(
            "/api/doctors/", self.doctor_payload(employee), format="json", **self.headers
        )
        self.assertEqual(created.status_code, drf_status.HTTP_201_CREATED, created.data)

        self.client.force_login(self.other_admin_user)
        response = self.client.get(
            "/api/doctors/", HTTP_X_HOSPITAL_ID=str(self.hospital_b.id)
        )
        self.assertEqual(response.status_code, drf_status.HTTP_200_OK)
        self.assertNotIn(str(created.data["id"]), {str(row["id"]) for row in response.data})

        departments = self.client.get(
            "/api/doctor-departments/", HTTP_X_HOSPITAL_ID=str(self.hospital_b.id)
        )
        self.assertEqual(departments.status_code, drf_status.HTTP_200_OK)
        self.assertNotIn(
            str(self.department_a.id), {str(row["id"]) for row in departments.data}
        )


class HospitalAdminDoctorDepartmentAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from apps.core.models import Department, DepartmentType

        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-DOCDEPT-A",
            name="DocDept Hospital A",
            address="Dhaka",
            phone="01755000001",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-DOCDEPT-B",
            name="DocDept Hospital B",
            address="Sylhet",
            phone="01755000002",
        )
        cls.dept_core_a = Department.objects.create(
            hospital=cls.hospital_a,
            name="Clinical A",
            department_type=DepartmentType.CLINICAL,
        )
        cls.admin_a = User.objects.create_user(
            email="admin.docdept.a@hms.org", password="Password123!"
        )
        Employee.objects.create(
            user=cls.admin_a,
            hospital=cls.hospital_a,
            department=cls.dept_core_a,
            employee_id="ADM-DD-A",
            designation="Hospital Admin",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.doctor_a = User.objects.create_user(
            email="doc.docdept.a@hms.org", password="Password123!"
        )
        Employee.objects.create(
            user=cls.doctor_a,
            hospital=cls.hospital_a,
            department=cls.dept_core_a,
            employee_id="DOC-DD-A",
            designation="Doctor",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.superuser = User.objects.create_superuser(
            email="super.docdept@hms.org", password="Password123!"
        )

    def test_hospital_admin_can_manage_doctor_departments_in_own_hospital(self):
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        self.client.force_login(self.admin_a)

        # Create (even if body tries to spoof hospital_b, hospital_id is forced from X-Hospital-ID)
        create_res = self.client.post(
            "/api/admin/doctor-departments/",
            {"name": "Cardiology", "description": "Heart care", "hospital": str(self.hospital_b.id)},
            format="json",
            **headers,
        )
        self.assertEqual(create_res.status_code, drf_status.HTTP_201_CREATED, create_res.data)
        self.assertEqual(str(create_res.data["hospital_id"]), str(self.hospital_a.id))
        dept_id = create_res.data["id"]

        # Duplicate name in same hospital rejected
        dup_res = self.client.post(
            "/api/admin/doctor-departments/",
            {"name": "cardiology"},
            format="json",
            **headers,
        )
        self.assertEqual(dup_res.status_code, drf_status.HTTP_400_BAD_REQUEST)

        # Update description & toggle active
        import json

        patch_res = self.client.patch(
            f"/api/admin/doctor-departments/{dept_id}/",
            data=json.dumps({"description": "Updated Cardiology", "is_active": False}),
            content_type="application/json",
            **headers,
        )
        self.assertEqual(patch_res.status_code, drf_status.HTTP_200_OK, patch_res.data)
        self.assertEqual(patch_res.data["is_active"], False)

        # Read-only endpoint only returns active departments
        ro_res = self.client.get("/api/doctor-departments/", **headers)
        self.assertEqual(ro_res.status_code, drf_status.HTTP_200_OK)
        self.assertNotIn(dept_id, {str(r["id"]) for r in ro_res.data})

    def test_unauthorized_roles_and_cross_hospital_access_rejected(self):
        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        headers_b = {"HTTP_X_HOSPITAL_ID": str(self.hospital_b.id)}

        # Non-admin doctor rejected on admin endpoint and read-only write
        self.client.force_login(self.doctor_a)
        self.assertEqual(
            self.client.post(
                "/api/admin/doctor-departments/",
                {"name": "Neurology"},
                format="json",
                **headers_a,
            ).status_code,
            drf_status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                "/api/doctor-departments/",
                {"name": "Neurology"},
                format="json",
                **headers_a,
            ).status_code,
            drf_status.HTTP_403_FORBIDDEN,
        )

        # Cross-hospital admin access rejected
        self.client.force_login(self.admin_a)
        self.assertEqual(
            self.client.post(
                "/api/admin/doctor-departments/",
                {"name": "Orthopedics"},
                format="json",
                **headers_b,
            ).status_code,
            drf_status.HTTP_403_FORBIDDEN,
        )

        # Superuser without X-Hospital-ID rejected
        self.client.force_login(self.superuser)
        self.assertEqual(
            self.client.post(
                "/api/admin/doctor-departments/",
                {"name": "Missing Context"},
                format="json",
            ).status_code,
            drf_status.HTTP_403_FORBIDDEN,
        )

    def test_l1_doctor_delete_with_schedule_returns_400(self):
        import datetime
        from django.utils import timezone
        from apps.clinic.models import DoctorSchedule

        dd = DoctorDepartment.objects.create(
            hospital=self.hospital_a, name="L1 Schedule Dept"
        )
        doc = Doctor.objects.create(
            hospital=self.hospital_a,
            department=dd,
            doctor_code="DOC-L1-PROT",
            first_name="Protected",
            last_name="Doctor",
            phone="+8801755000099",
        )
        DoctorSchedule.objects.create(
            hospital=self.hospital_a,
            doctor=doc,
            weekday=0,
            start_time=datetime.time(9, 0),
            end_time=datetime.time(12, 0),
            slot_minutes=15,
            max_patients=12,
            valid_from=timezone.localdate(),
        )

        self.client.force_login(self.admin_a)
        res = self.client.delete(
            f"/api/doctors/{doc.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, drf_status.HTTP_400_BAD_REQUEST)
        self.assertTrue(Doctor.objects.filter(id=doc.id).exists())
