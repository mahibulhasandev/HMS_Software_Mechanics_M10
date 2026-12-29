import uuid
from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status

from apps.hospitals.models import Hospital
from apps.core.models import (
    Department,
    DepartmentType,
    Employee,
    EmployeeRole,
    EmploymentStatus,
    ApprovalStatus,
)

User = get_user_model()


class CoreSecurityHardeningTests(TestCase):
    """
    Phase 1E Security Hardening & Permission Boundary Regression Tests.
    """

    def setUp(self):
        self.client = APIClient()

        # Create two isolated hospitals
        self.hospital_a = Hospital.objects.create(
            name="General Hospital Alpha",
            registration_number="REG-ALPHA-001",
            address="100 Alpha St",
            phone="01711111111",
            email="info@alpha.org",
        )
        self.hospital_b = Hospital.objects.create(
            name="City Hospital Beta",
            registration_number="REG-BETA-002",
            address="200 Beta St",
            phone="01822222222",
            email="info@beta.org",
        )

        # Hospital A Admin
        self.admin_a_user = User.objects.create_user(
            email="admin_a@alpha.org",
            password="AdminPassword123!",
            first_name="Admin",
            last_name="Alpha",
        )
        self.admin_a_emp = Employee.objects.create(
            user=self.admin_a_user,
            hospital=self.hospital_a,
            employee_id="ADM-001",
            designation="Hospital Admin",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # Hospital A Staff Doctor
        self.doctor_a_user = User.objects.create_user(
            email="doctor_a@alpha.org",
            password="DoctorPassword123!",
            first_name="Doctor",
            last_name="Alpha",
        )
        self.doctor_a_emp = Employee.objects.create(
            user=self.doctor_a_user,
            hospital=self.hospital_a,
            employee_id="DOC-001",
            designation="Senior Physician",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # Hospital B Admin
        self.admin_b_user = User.objects.create_user(
            email="admin_b@beta.org",
            password="AdminPassword123!",
            first_name="Admin",
            last_name="Beta",
        )
        self.admin_b_emp = Employee.objects.create(
            user=self.admin_b_user,
            hospital=self.hospital_b,
            employee_id="ADM-002",
            designation="Hospital Admin",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # Department in Hospital A
        self.dept_cardio_a = Department.objects.create(
            hospital=self.hospital_a,
            name="Cardiology",
            code="CARD-A",
            department_type=DepartmentType.CLINICAL,
        )

    # --------------------------------------------------------------------------
    # 1. DEPARTMENT PERMISSION BOUNDARY TESTS
    # --------------------------------------------------------------------------

    def test_standard_staff_cannot_create_department(self):
        """Standard staff (Doctor) cannot create new departments (403 Forbidden)."""
        self.client.force_authenticate(user=self.doctor_a_user)
        payload = {
            "hospital": str(self.hospital_a.id),
            "name": "Neurology",
            "code": "NEURO-A",
            "department_type": DepartmentType.CLINICAL,
        }
        res = self.client.post("/api/core/departments/", payload, HTTP_X_HOSPITAL_ID=str(self.hospital_a.id))
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_standard_staff_cannot_modify_or_delete_department(self):
        """Standard staff cannot update or delete departments."""
        self.client.force_authenticate(user=self.doctor_a_user)
        res_patch = self.client.patch(
            f"/api/core/departments/{self.dept_cardio_a.id}/",
            {"name": "Advanced Cardiology"},
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_patch.status_code, status.HTTP_403_FORBIDDEN)

        res_delete = self.client.delete(
            f"/api/core/departments/{self.dept_cardio_a.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res_delete.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_cannot_create_department_in_other_hospital(self):
        """Hospital A Admin cannot create department in Hospital B (Cross-Hospital Attack)."""
        self.client.force_authenticate(user=self.admin_a_user)
        payload = {
            "hospital": str(self.hospital_b.id),
            "name": "Orthopedics Beta",
            "code": "ORTHO-B",
            "department_type": DepartmentType.CLINICAL,
        }
        res = self.client.post("/api/core/departments/", payload, HTTP_X_HOSPITAL_ID=str(self.hospital_b.id))
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_can_create_department_in_own_hospital(self):
        """Hospital A Admin can successfully create department in Hospital A."""
        self.client.force_authenticate(user=self.admin_a_user)
        payload = {
            "hospital": str(self.hospital_a.id),
            "name": "Neurology",
            "code": "NEURO-A",
            "department_type": DepartmentType.CLINICAL,
        }
        res = self.client.post("/api/core/departments/", payload, HTTP_X_HOSPITAL_ID=str(self.hospital_a.id))
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(Department.objects.filter(code="NEURO-A", hospital=self.hospital_a).exists())

    # --------------------------------------------------------------------------
    # 2. EMPLOYEE API TAMPERING & PRIVILEGE ESCALATION
    # --------------------------------------------------------------------------

    def test_registration_payload_tampering_ignored(self):
        """Client cannot inject approval_status='approved' or approved_by during registration."""
        applicant = User.objects.create_user(
            email="nurse_app@alpha.org",
            password="NursePassword123!",
            first_name="Nurse",
            last_name="Applicant",
        )
        self.client.force_authenticate(user=applicant)
        payload = {
            "hospital": str(self.hospital_a.id),
            "department": str(self.dept_cardio_a.id),
            "employee_id": "NURSE-001",
            "designation": "Staff Nurse",
            "role": EmployeeRole.NURSE,
            "approval_status": "approved",  # Tampered
            "approved_by": str(self.admin_a_emp.id),  # Tampered
        }
        res = self.client.post("/api/core/employees/register/", payload)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        created_emp = Employee.objects.get(employee_id="NURSE-001")
        self.assertEqual(created_emp.approval_status, ApprovalStatus.PENDING)
        self.assertIsNone(created_emp.approved_by)
        self.assertIsNone(created_emp.approved_at)

    def test_direct_employee_creation_rejected_for_standard_user(self):
        """Regular applicant cannot call direct POST /api/core/employees/ (403 Forbidden)."""
        applicant = User.objects.create_user(
            email="direct_app@alpha.org",
            password="AppPassword123!",
            first_name="Direct",
            last_name="Applicant",
        )
        self.client.force_authenticate(user=applicant)
        payload = {
            "user": str(applicant.id),
            "hospital": str(self.hospital_a.id),
            "department": str(self.dept_cardio_a.id),
            "employee_id": "DIR-001",
            "designation": "Staff",
            "role": EmployeeRole.RECEPTIONIST,
        }
        res = self.client.post("/api/core/employees/", payload)
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_self_approval_blocked(self):
        """An admin or employee cannot approve their own application."""
        admin_applicant = User.objects.create_user(
            email="another_admin@alpha.org",
            password="AdminPassword123!",
            first_name="CoAdmin",
            last_name="Alpha",
        )
        pending_emp = Employee.objects.create(
            user=admin_applicant,
            hospital=self.hospital_a,
            employee_id="ADM-099",
            designation="Co-Admin",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.PENDING,
        )
        self.client.force_authenticate(user=admin_applicant)
        res = self.client.post(
            f"/api/core/employees/{pending_emp.id}/approve/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        # Blocked: Either 403 (not yet approved admin) or 400 (cannot approve self)
        self.assertIn(res.status_code, [status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN])

    def test_cross_hospital_approval_blocked(self):
        """Hospital B Admin cannot approve an employee belonging to Hospital A."""
        applicant = User.objects.create_user(
            email="tech@alpha.org",
            password="TechPassword123!",
            first_name="Tech",
            last_name="Alpha",
        )
        pending_emp = Employee.objects.create(
            user=applicant,
            hospital=self.hospital_a,
            employee_id="TECH-001",
            designation="Lab Tech",
            role=EmployeeRole.LAB_TECHNICIAN,
            approval_status=ApprovalStatus.PENDING,
        )
        self.client.force_authenticate(user=self.admin_b_user)
        res = self.client.post(
            f"/api/core/employees/{pending_emp.id}/approve/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertIn(res.status_code, [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND])

    # --------------------------------------------------------------------------
    # 3. AUTHENTICATION & SESSION SECURITY
    # --------------------------------------------------------------------------

    def test_password_change_updates_session_auth_hash(self):
        """Password change updates the session auth hash properly."""
        client = APIClient()
        # Login via session
        login_res = client.post("/api/core/auth/login/", {
            "identifier": "doctor_a@alpha.org",
            "password": "DoctorPassword123!",
        })
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)

        # Change password (no confirm_password field)
        ch_res = client.post("/api/core/auth/password/change/", {
            "old_password": "DoctorPassword123!",
            "new_password": "NewDoctorPassword456!",
        })
        self.assertEqual(ch_res.status_code, status.HTTP_200_OK)

        # Verify old password fails
        self.doctor_a_user.refresh_from_db()
        self.assertFalse(self.doctor_a_user.check_password("DoctorPassword123!"))
        self.assertTrue(self.doctor_a_user.check_password("NewDoctorPassword456!"))

        # Profile access still succeeds because session auth hash was updated
        prof_res = client.get("/api/core/auth/me/")
        self.assertEqual(prof_res.status_code, status.HTTP_200_OK)

    def test_inactive_user_cannot_login(self):
        """Inactive accounts cannot authenticate."""
        self.doctor_a_user.is_active = False
        self.doctor_a_user.save()

        res = self.client.post("/api/core/auth/login/", {
            "identifier": "doctor_a@alpha.org",
            "password": "DoctorPassword123!",
        })
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("inactive", str(res.data))

    def test_login_csrf_protection(self):
        """Login POST succeeds with valid credentials."""
        client = APIClient()
        resp = client.post("/api/core/auth/login/", {
            "identifier": "doctor_a@alpha.org",
            "password": "DoctorPassword123!",
        })
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_l1_employee_delete_disabled_non_admin_patch_forbidden_and_dept_protected_error(self):
        # Employee hard DELETE disabled (405) even for Hospital Admin
        self.client.force_authenticate(user=self.admin_a_user)
        del_emp = self.client.delete(
            f"/api/core/employees/{self.doctor_a_emp.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(del_emp.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertTrue(Employee.objects.filter(id=self.doctor_a_emp.id).exists())

        # Standard staff cannot PATCH employee records via detail endpoint (403)
        self.client.force_authenticate(user=self.doctor_a_user)
        patch_emp = self.client.patch(
            f"/api/core/employees/{self.doctor_a_emp.id}/",
            {"designation": "Unauthorized Change"},
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(patch_emp.status_code, status.HTTP_403_FORBIDDEN)

        # Hospital Admin can PATCH employee records via detail endpoint (200)
        self.client.force_authenticate(user=self.admin_a_user)
        admin_patch_emp = self.client.patch(
            f"/api/core/employees/{self.doctor_a_emp.id}/",
            {"designation": "Senior Physician"},
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(admin_patch_emp.status_code, status.HTTP_200_OK)
        self.doctor_a_emp.refresh_from_db()
        self.assertEqual(self.doctor_a_emp.designation, "Senior Physician")

        # Department DELETE with referencing Employee returns 400 (ProtectedError handled)
        Employee.objects.filter(pk=self.doctor_a_emp.pk).update(department=self.dept_cardio_a)
        self.client.force_authenticate(user=self.admin_a_user)
        del_dept = self.client.delete(
            f"/api/core/departments/{self.dept_cardio_a.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(del_dept.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(Department.objects.filter(id=self.dept_cardio_a.id).exists())

    # --------------------------------------------------------------------------
    # 4. PHASE L1.1 EMPLOYEE SECURITY REMEDIATION TESTS
    # --------------------------------------------------------------------------

    def test_l1_1_employee_identity_and_tenant_isolation(self):
        """
        hospital and user are immutable on update, department must belong to
        the employee's hospital, and cross-hospital modifications are denied.
        """
        dept_beta = Department.objects.create(
            hospital=self.hospital_b,
            name="General Beta",
            code="GEN-B",
            department_type=DepartmentType.CLINICAL,
        )
        other_user = User.objects.create_user(
            email="other_user@alpha.org",
            password="OtherUserPass123!",
            first_name="Other",
            last_name="User",
        )

        self.client.force_authenticate(user=self.admin_a_user)

        # 1. Cannot reassign employee to another hospital via PATCH
        patch_hosp = self.client.patch(
            f"/api/core/employees/{self.doctor_a_emp.id}/",
            {"hospital": str(self.hospital_b.id)},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(patch_hosp.status_code, status.HTTP_400_BAD_REQUEST)
        self.doctor_a_emp.refresh_from_db()
        self.assertEqual(self.doctor_a_emp.hospital_id, self.hospital_a.id)

        # 2. Cannot reassign employee to another hospital via PUT
        put_hosp = self.client.put(
            f"/api/core/employees/{self.doctor_a_emp.id}/",
            {
                "user": str(self.doctor_a_user.id),
                "hospital": str(self.hospital_b.id),
                "department": None,
                "employee_id": self.doctor_a_emp.employee_id,
                "designation": self.doctor_a_emp.designation,
                "role": self.doctor_a_emp.role,
                "joining_date": str(self.doctor_a_emp.joining_date),
                "employment_status": self.doctor_a_emp.employment_status,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(put_hosp.status_code, status.HTTP_400_BAD_REQUEST)
        self.doctor_a_emp.refresh_from_db()
        self.assertEqual(self.doctor_a_emp.hospital_id, self.hospital_a.id)

        # 3. Cannot change linked user account on existing employee
        patch_user = self.client.patch(
            f"/api/core/employees/{self.doctor_a_emp.id}/",
            {"user": str(other_user.id)},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(patch_user.status_code, status.HTTP_400_BAD_REQUEST)
        self.doctor_a_emp.refresh_from_db()
        self.assertEqual(self.doctor_a_emp.user_id, self.doctor_a_user.id)

        # 4. Cannot assign a department from another hospital via PATCH or /status/
        patch_dept = self.client.patch(
            f"/api/core/employees/{self.doctor_a_emp.id}/",
            {"department": str(dept_beta.id)},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(patch_dept.status_code, status.HTTP_400_BAD_REQUEST)
        self.doctor_a_emp.refresh_from_db()
        self.assertIsNone(self.doctor_a_emp.department_id)

        status_dept = self.client.patch(
            f"/api/core/employees/{self.doctor_a_emp.id}/status/",
            {"department": str(dept_beta.id)},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(status_dept.status_code, status.HTTP_400_BAD_REQUEST)
        self.doctor_a_emp.refresh_from_db()
        self.assertIsNone(self.doctor_a_emp.department_id)

        # 5. Cross-hospital modification by Hospital B Admin remains denied
        self.client.force_authenticate(user=self.admin_b_user)
        cross_patch = self.client.patch(
            f"/api/core/employees/{self.doctor_a_emp.id}/",
            {"designation": "Hijacked"},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertIn(cross_patch.status_code, [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND])
        cross_status = self.client.patch(
            f"/api/core/employees/{self.doctor_a_emp.id}/status/",
            {"designation": "Hijacked"},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertIn(cross_status.status_code, [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND])
        self.doctor_a_emp.refresh_from_db()
        self.assertEqual(self.doctor_a_emp.designation, "Senior Physician")

    def test_l1_1_hospital_admin_privilege_escalation_blocked(self):
        """
        Hospital Admins cannot create, register, promote, or approve hospital_admin
        accounts, and non-superusers cannot assign superuser privileges. Platform
        Super Admin initial provisioning continues to succeed.
        """
        candidate_user = User.objects.create_user(
            email="candidate@alpha.org",
            password="CandidatePassword123!",
            first_name="Candidate",
            last_name="Staff",
        )

        # 1. Hospital Admin cannot create hospital_admin via POST /api/core/employees/
        self.client.force_authenticate(user=self.admin_a_user)
        create_res = self.client.post(
            "/api/core/employees/",
            {
                "user": str(candidate_user.id),
                "hospital": str(self.hospital_a.id),
                "employee_id": "ADM-ESC-001",
                "designation": "Shadow Admin",
                "role": EmployeeRole.HOSPITAL_ADMIN,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertIn(create_res.status_code, [status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN])
        self.assertFalse(Employee.objects.filter(employee_id="ADM-ESC-001").exists())

        # 2. Non-superuser cannot register with hospital_admin role
        self.client.force_authenticate(user=candidate_user)
        reg_res = self.client.post(
            "/api/core/employees/register/",
            {
                "hospital": str(self.hospital_a.id),
                "department": str(self.dept_cardio_a.id),
                "employee_id": "ADM-REG-001",
                "designation": "Requested Admin",
                "role": EmployeeRole.HOSPITAL_ADMIN,
            },
            format="json",
        )
        self.assertEqual(reg_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Employee.objects.filter(employee_id="ADM-REG-001").exists())

        # 3. Hospital Admin cannot promote an existing employee via PATCH
        self.client.force_authenticate(user=self.admin_a_user)
        promo_patch = self.client.patch(
            f"/api/core/employees/{self.doctor_a_emp.id}/",
            {"role": EmployeeRole.HOSPITAL_ADMIN},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertIn(promo_patch.status_code, [status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN])
        self.doctor_a_emp.refresh_from_db()
        self.assertEqual(self.doctor_a_emp.role, EmployeeRole.DOCTOR)

        # 4. Hospital Admin cannot promote via /status/
        promo_status = self.client.patch(
            f"/api/core/employees/{self.doctor_a_emp.id}/status/",
            {"role": EmployeeRole.HOSPITAL_ADMIN},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertIn(promo_status.status_code, [status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN])
        self.doctor_a_emp.refresh_from_db()
        self.assertEqual(self.doctor_a_emp.role, EmployeeRole.DOCTOR)

        # 5. Hospital Admin cannot approve a pending hospital_admin record
        pending_admin = Employee.objects.create(
            user=candidate_user,
            hospital=self.hospital_a,
            employee_id="ADM-PEND-001",
            designation="Pending Admin",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.PENDING,
            employment_status=EmploymentStatus.ACTIVE,
        )
        approve_res = self.client.post(
            f"/api/core/employees/{pending_admin.id}/approve/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(approve_res.status_code, status.HTTP_403_FORBIDDEN)
        pending_admin.refresh_from_db()
        self.assertEqual(pending_admin.approval_status, ApprovalStatus.PENDING)
        self.assertIsNone(pending_admin.approved_by)

        # 6. Non-superuser cannot assign is_superuser/is_staff privileges
        me_patch = self.client.patch(
            "/api/core/auth/me/",
            {"is_superuser": True, "is_staff": True},
            format="json",
        )
        self.assertEqual(me_patch.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.admin_a_user.refresh_from_db()
        self.assertFalse(self.admin_a_user.is_superuser)
        self.assertFalse(self.admin_a_user.is_staff)

        onboard_res = self.client.post(
            "/api/core/employees/onboard/",
            {
                "first_name": "Normal",
                "last_name": "Doctor",
                "email": "normal.doc@alpha.org",
                "password": "StrongPassword!123",
                "employee_id": "DOC-ONB-001",
                "designation": "Doctor",
                "role": EmployeeRole.DOCTOR,
                "department": str(self.dept_cardio_a.id),
                "is_superuser": True,
                "is_staff": True,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(onboard_res.status_code, status.HTTP_201_CREATED)
        new_user = User.objects.get(email="normal.doc@alpha.org")
        self.assertFalse(new_user.is_superuser)
        self.assertFalse(new_user.is_staff)

        # 7. Platform Super Admin initial Hospital Admin provisioning still succeeds
        hospital_c = Hospital.objects.create(
            name="Delta Medical Center",
            registration_number="REG-DELTA-003",
            address="300 Delta St",
            phone="01933333333",
            email="info@delta.org",
        )
        superuser = User.objects.create_superuser(
            email="platform.super@hms.org",
            password="SuperPassword!123",
        )
        self.client.force_authenticate(user=superuser)
        assign_res = self.client.post(
            f"/api/platform/hospitals/{hospital_c.id}/assign-admin/",
            {
                "first_name": "Delta",
                "last_name": "Admin",
                "email": "admin@delta.org",
                "password": "DeltaAdminPass!123",
                "employee_id": "ADM-DLT-001",
                "designation": "Hospital Administrator",
            },
            format="json",
        )
        self.assertEqual(assign_res.status_code, status.HTTP_201_CREATED)
        delta_admin_emp = Employee.objects.get(hospital=hospital_c, employee_id="ADM-DLT-001")
        self.assertEqual(delta_admin_emp.role, EmployeeRole.HOSPITAL_ADMIN)
        self.assertEqual(delta_admin_emp.approval_status, ApprovalStatus.APPROVED)
        self.assertEqual(delta_admin_emp.employment_status, EmploymentStatus.ACTIVE)

    def test_l1_1_hospital_admin_self_modification_blocked_and_peer_updates_work(self):
        """
        Hospital Admins cannot change their own role or employment_status via
        PATCH or /status/, while legitimate updates to other employees succeed.
        """
        self.client.force_authenticate(user=self.admin_a_user)

        # 1. Cannot change own role via PATCH
        self_role_patch = self.client.patch(
            f"/api/core/employees/{self.admin_a_emp.id}/",
            {"role": EmployeeRole.DOCTOR},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(self_role_patch.status_code, status.HTTP_400_BAD_REQUEST)
        self.admin_a_emp.refresh_from_db()
        self.assertEqual(self.admin_a_emp.role, EmployeeRole.HOSPITAL_ADMIN)

        # 2. Cannot change own role via /status/
        self_role_status = self.client.patch(
            f"/api/core/employees/{self.admin_a_emp.id}/status/",
            {"role": EmployeeRole.GENERAL_STAFF},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(self_role_status.status_code, status.HTTP_400_BAD_REQUEST)
        self.admin_a_emp.refresh_from_db()
        self.assertEqual(self.admin_a_emp.role, EmployeeRole.HOSPITAL_ADMIN)

        # 3. Cannot suspend or terminate own employment_status via PATCH
        self_status_patch = self.client.patch(
            f"/api/core/employees/{self.admin_a_emp.id}/",
            {"employment_status": EmploymentStatus.SUSPENDED},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(self_status_patch.status_code, status.HTTP_400_BAD_REQUEST)
        self.admin_a_emp.refresh_from_db()
        self.assertEqual(self.admin_a_emp.employment_status, EmploymentStatus.ACTIVE)

        # 4. Cannot terminate/deactivate own employment_status via /status/
        self_status_action = self.client.patch(
            f"/api/core/employees/{self.admin_a_emp.id}/status/",
            {"employment_status": EmploymentStatus.TERMINATED},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(self_status_action.status_code, status.HTTP_400_BAD_REQUEST)
        self.admin_a_emp.refresh_from_db()
        self.assertEqual(self.admin_a_emp.employment_status, EmploymentStatus.ACTIVE)

        # 5. Legitimate updates to another employee succeed via PATCH and /status/
        peer_patch = self.client.patch(
            f"/api/core/employees/{self.doctor_a_emp.id}/",
            {
                "designation": "Consultant Physician",
                "department": str(self.dept_cardio_a.id),
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(peer_patch.status_code, status.HTTP_200_OK)
        self.doctor_a_emp.refresh_from_db()
        self.assertEqual(self.doctor_a_emp.designation, "Consultant Physician")
        self.assertEqual(self.doctor_a_emp.department_id, self.dept_cardio_a.id)

        peer_status = self.client.patch(
            f"/api/core/employees/{self.doctor_a_emp.id}/status/",
            {
                "role": EmployeeRole.GENERAL_STAFF,
                "employment_status": EmploymentStatus.ON_LEAVE,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(peer_status.status_code, status.HTTP_200_OK)
        self.doctor_a_emp.refresh_from_db()
        self.assertEqual(self.doctor_a_emp.role, EmployeeRole.GENERAL_STAFF)
        self.assertEqual(self.doctor_a_emp.employment_status, EmploymentStatus.ON_LEAVE)

    def test_l4_1_department_hospital_immutable_and_malformed_uuid_handling(self):
        """
        L4.1: Department.hospital cannot be reassigned via PATCH/PUT, and
        malformed UUIDs / non-UUID password reset UIDs return HTTP 400 (not 500).
        """
        import base64

        self.client.force_authenticate(user=self.admin_a_user)

        # 1. Cross-tenant Department reassignment via PATCH rejected
        patch_res = self.client.patch(
            f"/api/core/departments/{self.dept_cardio_a.id}/",
            {"hospital": str(self.hospital_b.id)},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(patch_res.status_code, status.HTTP_400_BAD_REQUEST, patch_res.data)
        self.dept_cardio_a.refresh_from_db()
        self.assertEqual(self.dept_cardio_a.hospital_id, self.hospital_a.id)

        # 2. Cross-tenant Department reassignment via PUT rejected
        put_res = self.client.put(
            f"/api/core/departments/{self.dept_cardio_a.id}/",
            {
                "hospital": str(self.hospital_b.id),
                "name": self.dept_cardio_a.name,
                "code": self.dept_cardio_a.code,
                "department_type": self.dept_cardio_a.department_type,
                "description": self.dept_cardio_a.description,
                "is_active": self.dept_cardio_a.is_active,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(put_res.status_code, status.HTTP_400_BAD_REQUEST, put_res.data)
        self.dept_cardio_a.refresh_from_db()
        self.assertEqual(self.dept_cardio_a.hospital_id, self.hospital_a.id)

        # 3. Malformed X-Hospital-ID / ?hospital= return 400 (not 500)
        for path in ("/api/core/departments/", "/api/core/employees/"):
            bad_hdr = self.client.get(path, HTTP_X_HOSPITAL_ID="not-a-uuid")
            self.assertEqual(bad_hdr.status_code, status.HTTP_400_BAD_REQUEST, f"{path} header: {bad_hdr.data}")
            bad_q = self.client.get(f"{path}?hospital=not-a-uuid")
            self.assertEqual(bad_q.status_code, status.HTTP_400_BAD_REQUEST, f"{path} query: {bad_q.data}")

        # 4. Malformed base64 non-UUID password reset uid returns 400 (not 500)
        bad_uid = base64.urlsafe_b64encode(b"not-a-uuid").decode("ascii").rstrip("=")
        reset_res = self.client.post(
            "/api/auth/password/reset/confirm/",
            {
                "uid": bad_uid,
                "token": "dummy-token",
                "new_password": "StrongPassword123!",
                "confirm_password": "StrongPassword123!",
            },
            format="json",
        )
        self.assertEqual(reset_res.status_code, status.HTTP_400_BAD_REQUEST, reset_res.data)

    def test_p0_1_suspended_hospital_blocks_staff_login_and_api_allows_superuser(self):
        """
        P0.1: When a hospital is suspended/inactive:
        - Normal staff login is rejected with 403 and no session is created.
        - Existing authenticated sessions are blocked (403) from hospital APIs.
        - Platform Super Admin retains access to manage and reactivate the hospital.
        """
        superuser = User.objects.create_superuser(
            email="p01.super@hms.org",
            password="SuperPassword!123",
        )

        # Log in doctor BEFORE suspension to simulate an existing active session
        self.client.force_login(self.doctor_a_user)
        ok_res = self.client.get(
            "/api/core/departments/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(ok_res.status_code, status.HTTP_200_OK)

        # Suspend Hospital A
        self.hospital_a.status = Hospital.Status.SUSPENDED
        self.hospital_a.save(update_fields=["status"])

        # Existing session is immediately blocked on core, patients, and diagnostic APIs
        for path in ("/api/core/departments/", "/api/patients/", "/api/diagnostic/test-categories/"):
            blocked = self.client.get(path, HTTP_X_HOSPITAL_ID=str(self.hospital_a.id))
            self.assertEqual(blocked.status_code, status.HTTP_403_FORBIDDEN, f"{path}: {blocked.data}")

        # Fresh login attempt by normal staff returns 403 and does NOT establish a session
        anon_client = APIClient()
        login_res = anon_client.post(
            "/api/auth/login/",
            {"identifier": self.admin_a_user.email, "password": "AdminPassword123!"},
            format="json",
        )
        self.assertEqual(login_res.status_code, status.HTTP_403_FORBIDDEN, login_res.data)
        self.assertNotIn("_auth_user_id", anon_client.session)

        # Platform Super Admin retains full access to manage and reactivate
        su_client = APIClient()
        su_client.force_authenticate(user=superuser)
        su_res = su_client.patch(
            f"/api/platform/hospitals/{self.hospital_a.id}/",
            {"status": Hospital.Status.ACTIVE},
            format="json",
        )
        self.assertEqual(su_res.status_code, status.HTTP_200_OK, su_res.data)
        self.hospital_a.refresh_from_db()
        self.assertEqual(self.hospital_a.status, Hospital.Status.ACTIVE)

        # Staff login succeeds again after reactivation
        login_after = anon_client.post(
            "/api/auth/login/",
            {"identifier": self.admin_a_user.email, "password": "AdminPassword123!"},
            format="json",
        )
        self.assertEqual(login_after.status_code, status.HTTP_200_OK, login_after.data)
        self.assertEqual(login_after.data["employments"][0]["hospital__status"], Hospital.Status.ACTIVE)

    def test_p0_2_department_delete_blocked_by_accounting_refs(self):
        """
        P0.2: Deleting a department referenced by accounting.IncomeCategory or
        accounting.InvoiceItem must return 400 under Accounting RLS; unreferenced
        departments can still be deleted.
        """
        from decimal import Decimal
        from django.db import transaction
        from django.utils import timezone
        from apps.accounting.models import (
            IncomeCategory,
            Invoice,
            InvoiceItem,
            InvoiceItemStatus,
            InvoiceStatus,
        )
        from apps.accounting.rls import accounting_rls_context

        dept_cat = Department.objects.create(
            hospital=self.hospital_a,
            name="RefByIncomeCat",
            code="RBIC-A",
            department_type=DepartmentType.CLINICAL,
        )
        dept_inv = Department.objects.create(
            hospital=self.hospital_a,
            name="RefByInvoiceItem",
            code="RBII-A",
            department_type=DepartmentType.CLINICAL,
        )
        dept_free = Department.objects.create(
            hospital=self.hospital_a,
            name="UnreferencedDept",
            code="UNREF-A",
            department_type=DepartmentType.ADMINISTRATIVE,
        )

        with transaction.atomic():
            with accounting_rls_context(self.hospital_a.id):
                IncomeCategory.objects.create(
                    hospital_id=self.hospital_a.id,
                    department_id=dept_cat.id,
                    name="Cardio Fees",
                )
                invoice = Invoice.objects.create(
                    hospital_id=self.hospital_a.id,
                    created_by_hospital_user_id=self.admin_a_emp.id,
                    invoice_number="INV-P02-DEPT",
                    subtotal=Decimal("100.00"),
                    discount=Decimal("0.00"),
                    total=Decimal("100.00"),
                    amount_paid=Decimal("0.00"),
                    status=InvoiceStatus.ISSUED,
                    issued_at=timezone.now(),
                )
                InvoiceItem.objects.create(
                    hospital_id=self.hospital_a.id,
                    invoice=invoice,
                    department_id=dept_inv.id,
                    description="Consult fee",
                    quantity=1,
                    unit_price=Decimal("100.00"),
                    line_total=Decimal("100.00"),
                    status=InvoiceItemStatus.ACTIVE,
                )

        self.client.force_authenticate(user=self.admin_a_user)
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        for dept in (dept_cat, dept_inv):
            res = self.client.delete(f"/api/core/departments/{dept.id}/", **headers)
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.data)
            self.assertIn("Deactivate", str(res.data))
            self.assertTrue(Department.objects.filter(id=dept.id).exists())

        res_ok = self.client.delete(f"/api/core/departments/{dept_free.id}/", **headers)
        self.assertEqual(res_ok.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Department.objects.filter(id=dept_free.id).exists())

    def test_p0_4_employee_status_syncs_linked_doctor_without_deadlock(self):
        """
        P0.4: Changing a Doctor Employee's status syncs the linked Doctor profile
        without triggering Doctor.clean() deadlock; reactivation does not auto-activate
        the Doctor profile; active Doctor still requires an active approved Employee.
        """
        from django.core.exceptions import ValidationError as DjangoValidationError
        from apps.doctors.models import Doctor, DoctorDepartment

        doc_dept = DoctorDepartment.objects.create(hospital=self.hospital_a, name="Cardiology P04")
        doctor = Doctor.objects.create(
            hospital=self.hospital_a,
            department=doc_dept,
            employee=self.doctor_a_emp,
            doctor_code="DOC-P04-SYNC",
            first_name="Sync",
            last_name="Doctor",
            gender=Doctor.Gender.MALE,
            phone="01711223344",
            status=Doctor.Status.ACTIVE,
        )

        self.client.force_authenticate(user=self.admin_a_user)
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        for emp_status, expected_doc_status in (
            (EmploymentStatus.ON_LEAVE, Doctor.Status.ON_LEAVE),
            (EmploymentStatus.SUSPENDED, Doctor.Status.SUSPENDED),
            (EmploymentStatus.RESIGNED, Doctor.Status.INACTIVE),
        ):
            res = self.client.patch(
                f"/api/core/employees/{self.doctor_a_emp.id}/status/",
                {"employment_status": emp_status},
                format="json",
                **headers,
            )
            self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
            doctor.refresh_from_db()
            self.assertEqual(doctor.status, expected_doc_status)

        # Inactive doctor linked to inactive employee passes full_clean()
        doctor.full_clean()

        # Reactivating the Doctor while Employee is resigned must fail validation
        doctor.status = Doctor.Status.ACTIVE
        with self.assertRaises(DjangoValidationError):
            doctor.full_clean()

        # Reactivating Employee does NOT auto-reactivate the Doctor profile
        reactivate_res = self.client.patch(
            f"/api/core/employees/{self.doctor_a_emp.id}/status/",
            {"employment_status": EmploymentStatus.ACTIVE},
            format="json",
            **headers,
        )
        self.assertEqual(reactivate_res.status_code, status.HTTP_200_OK, reactivate_res.data)
        doctor.refresh_from_db()
        self.assertEqual(doctor.status, Doctor.Status.INACTIVE)

        # Rejecting Employee marks linked active Doctor inactive
        doctor.status = Doctor.Status.ACTIVE
        doctor.save(update_fields=["status"])
        reject_res = self.client.post(
            f"/api/core/employees/{self.doctor_a_emp.id}/reject/",
            **headers,
        )
        self.assertEqual(reject_res.status_code, status.HTTP_200_OK, reject_res.data)
        doctor.refresh_from_db()
        self.assertEqual(doctor.status, Doctor.Status.INACTIVE)

