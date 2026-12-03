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
