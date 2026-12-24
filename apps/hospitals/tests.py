from decimal import Decimal
import uuid

from django.test import TestCase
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


class HospitalManagementSecurityTests(TestCase):
    """
    Comprehensive security and workflow tests for Phase 1 Hospital Management APIs.
    Covers:
    - Platform Super Admin endpoints (/api/platform/hospitals/)
    - Hospital Admin endpoints (/api/admin/hospital-profile/)
    - Anonymous, staff, hospital admin, and superuser access levels
    - Cross-tenant access rejection
    - Field immutability on Hospital Admin PATCH
    - Duplicate registration number validation
    - Activation and suspension endpoints
    """

    def setUp(self):
        self.client = APIClient()

        # 1. Hospitals
        self.hosp_alpha = Hospital.objects.create(
            name="Alpha Medical Center",
            registration_number="REG-ALPHA-001",
            address="100 Alpha Blvd",
            phone="+10000000001",
            email="contact@alpha.com",
            status=Hospital.Status.ACTIVE,
            timezone="Asia/Dhaka",
        )
        self.hosp_beta = Hospital.objects.create(
            name="Beta General Hospital",
            registration_number="REG-BETA-002",
            address="200 Beta Road",
            phone="+20000000002",
            email="contact@beta.com",
            status=Hospital.Status.SUSPENDED,
            timezone="Asia/Dhaka",
        )

        # 2. Departments
        self.dept_alpha_admin = Department.objects.create(
            hospital=self.hosp_alpha,
            name="Administration Alpha",
            department_type=DepartmentType.ADMINISTRATIVE,
        )
        self.dept_alpha_clinic = Department.objects.create(
            hospital=self.hosp_alpha,
            name="Clinic Alpha",
            department_type=DepartmentType.CLINICAL,
        )
        self.dept_beta_admin = Department.objects.create(
            hospital=self.hosp_beta,
            name="Administration Beta",
            department_type=DepartmentType.ADMINISTRATIVE,
        )

        # 3. Platform Super Admin (is_superuser=True)
        self.super_user = User.objects.create_superuser(
            email="superadmin@hms.com",
            password="SuperPassword123!",
            first_name="Platform",
            last_name="Superuser",
        )

        # 4. Standard Staff / is_staff=True user who is NOT a superuser
        self.staff_user = User.objects.create_user(
            email="staff@hms.com",
            password="StaffPassword123!",
            first_name="Global",
            last_name="Staff",
            is_staff=True,
            is_superuser=False,
        )

        # 5. Hospital Admin for Alpha
        self.user_admin_alpha = User.objects.create_user(
            email="admin.alpha@alpha.com",
            password="AdminPassword123!",
            first_name="Alice",
            last_name="Admin",
        )
        self.emp_admin_alpha = Employee.objects.create(
            user=self.user_admin_alpha,
            hospital=self.hosp_alpha,
            department=self.dept_alpha_admin,
            employee_id="EMP-ALICE-01",
            designation="Managing Director",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # 6. Doctor in Alpha (Normal Staff)
        self.user_doc_alpha = User.objects.create_user(
            email="doc.alpha@alpha.com",
            password="DocPassword123!",
            first_name="David",
            last_name="Doctor",
        )
        self.emp_doc_alpha = Employee.objects.create(
            user=self.user_doc_alpha,
            hospital=self.hosp_alpha,
            department=self.dept_alpha_clinic,
            employee_id="EMP-DAVID-02",
            designation="Consultant",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # 7. Hospital Admin for Beta
        self.user_admin_beta = User.objects.create_user(
            email="admin.beta@beta.com",
            password="AdminPassword123!",
            first_name="Bob",
            last_name="AdminBeta",
        )
        self.emp_admin_beta = Employee.objects.create(
            user=self.user_admin_beta,
            hospital=self.hosp_beta,
            department=self.dept_beta_admin,
            employee_id="EMP-BOB-01",
            designation="Director Beta",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

    # ==========================================================================
    # 1. PLATFORM SUPER ADMIN ACCESS & SECURITY TESTS
    # ==========================================================================

    def test_anonymous_denied_platform_endpoints(self):
        """Unauthenticated requests are denied access to platform endpoints."""
        res_list = self.client.get("/api/platform/hospitals/")
        self.assertEqual(res_list.status_code, status.HTTP_403_FORBIDDEN)

        res_post = self.client.post("/api/platform/hospitals/", {"name": "Test"})
        self.assertEqual(res_post.status_code, status.HTTP_403_FORBIDDEN)

    def test_regular_staff_denied_platform_endpoints(self):
        """Global is_staff user who is not a superuser is rejected (403)."""
        self.client.force_login(self.staff_user)
        response = self.client.get("/api/platform/hospitals/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_hospital_admin_denied_platform_endpoints(self):
        """Hospital admin has zero access to platform super admin endpoints."""
        self.client.force_login(self.user_admin_alpha)
        response = self.client.get("/api/platform/hospitals/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        # Trying to create a hospital as a hospital admin
        payload = {
            "name": "Unauthorized Hospital",
            "registration_number": "REG-UNAUTH-01",
            "address": "Nowhere",
            "phone": "+19999999999",
            "email": "unauth@hospital.com",
        }
        res_create = self.client.post("/api/platform/hospitals/", payload, format="json")
        self.assertEqual(res_create.status_code, status.HTTP_403_FORBIDDEN)

    def test_superuser_can_list_and_create_hospitals(self):
        """Superuser successfully lists and creates hospitals."""
        self.client.force_login(self.super_user)

        # List
        res_list = self.client.get("/api/platform/hospitals/")
        self.assertEqual(res_list.status_code, status.HTTP_200_OK)
        data = res_list.data.get("results", res_list.data) if isinstance(res_list.data, dict) else res_list.data
        self.assertEqual(len(data), 2)

        # Create
        new_payload = {
            "name": "Gamma Super Clinic",
            "registration_number": "REG-GAMMA-003",
            "address": "300 Gamma Way",
            "phone": "+30000000003",
            "email": "info@gamma.com",
            "status": "active",
            "timezone": "Asia/Dhaka",
        }
        res_create = self.client.post("/api/platform/hospitals/", new_payload, format="json")
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_create.data["name"], "Gamma Super Clinic")
        self.assertTrue(Hospital.objects.filter(registration_number="REG-GAMMA-003").exists())

    def test_duplicate_registration_number_rejected(self):
        """Creating or updating a hospital with an existing registration number is rejected."""
        self.client.force_login(self.super_user)
        payload = {
            "name": "Duplicate Reg Clinic",
            "registration_number": "REG-ALPHA-001",  # Existing in self.hosp_alpha
            "address": "123 Somewhere",
            "phone": "+18888888888",
            "email": "dup@clinic.com",
        }
        res = self.client.post("/api/platform/hospitals/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("registration_number", str(res.data))

    def test_superuser_activate_and_suspend_hospital(self):
        """Superuser can activate and suspend hospitals via dedicated actions."""
        self.client.force_login(self.super_user)

        # 1. Activate suspended Hospital Beta
        res_act = self.client.post(f"/api/platform/hospitals/{self.hosp_beta.id}/activate/")
        self.assertEqual(res_act.status_code, status.HTTP_200_OK)
        self.hosp_beta.refresh_from_db()
        self.assertEqual(self.hosp_beta.status, Hospital.Status.ACTIVE)

        # Activate again returns 400
        res_act_dup = self.client.post(f"/api/platform/hospitals/{self.hosp_beta.id}/activate/")
        self.assertEqual(res_act_dup.status_code, status.HTTP_400_BAD_REQUEST)

        # 2. Suspend active Hospital Alpha
        res_susp = self.client.post(f"/api/platform/hospitals/{self.hosp_alpha.id}/suspend/")
        self.assertEqual(res_susp.status_code, status.HTTP_200_OK)
        self.hosp_alpha.refresh_from_db()
        self.assertEqual(self.hosp_alpha.status, Hospital.Status.SUSPENDED)

    # ==========================================================================
    # 2. HOSPITAL ADMIN PROFILE ACCESS & SECURITY TESTS
    # ==========================================================================

    def test_anonymous_denied_hospital_profile(self):
        """Anonymous user cannot access hospital profile."""
        res = self.client.get("/api/admin/hospital-profile/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_regular_doctor_denied_hospital_profile(self):
        """Regular employee (Doctor) is rejected from Hospital Admin profile API."""
        self.client.force_login(self.user_doc_alpha)
        res = self.client.get(
            "/api/admin/hospital-profile/",
            HTTP_X_HOSPITAL_ID=str(self.hosp_alpha.id),
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_hospital_admin_can_retrieve_own_hospital(self):
        """Hospital Admin retrieves own hospital profile details."""
        self.client.force_login(self.user_admin_alpha)
        res = self.client.get(
            "/api/admin/hospital-profile/",
            HTTP_X_HOSPITAL_ID=str(self.hosp_alpha.id),
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["id"], str(self.hosp_alpha.id))
        self.assertEqual(res.data["name"], "Alpha Medical Center")
        self.assertEqual(res.data["registration_number"], "REG-ALPHA-001")

    def test_hospital_admin_cross_tenant_denied(self):
        """Hospital Admin of Alpha cannot access Hospital Beta profile."""
        self.client.force_login(self.user_admin_alpha)
        # Attempting to read Hospital Beta using Hospital Beta's ID in header
        res = self.client.get(
            "/api/admin/hospital-profile/",
            HTTP_X_HOSPITAL_ID=str(self.hosp_beta.id),
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_hospital_admin_can_update_permitted_fields(self):
        """Hospital Admin can update address, phone, email, and name."""
        self.client.force_login(self.user_admin_alpha)
        update_data = {
            "name": "Alpha Medical Center & Research",
            "address": "150 Renovated Alpha Blvd",
            "phone": "+10000000099",
            "email": "new.contact@alpha.com",
        }
        res = self.client.patch(
            "/api/admin/hospital-profile/",
            update_data,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hosp_alpha.id),
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.hosp_alpha.refresh_from_db()
        self.assertEqual(self.hosp_alpha.name, "Alpha Medical Center & Research")
        self.assertEqual(self.hosp_alpha.address, "150 Renovated Alpha Blvd")
        self.assertEqual(self.hosp_alpha.phone, "+10000000099")
        self.assertEqual(self.hosp_alpha.email, "new.contact@alpha.com")

    def test_hospital_admin_cannot_change_protected_fields(self):
        """
        Hospital Admin attempts to change protected fields (registration_number, status, id).
        Protected fields are read-only and must be ignored or remain unchanged.
        """
        self.client.force_login(self.user_admin_alpha)
        malicious_data = {
            "id": str(uuid.uuid4()),
            "registration_number": "HACKED-REG-999",
            "status": "suspended",
            "name": "Valid Name Change",
        }
        res = self.client.patch(
            "/api/admin/hospital-profile/",
            malicious_data,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hosp_alpha.id),
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.hosp_alpha.refresh_from_db()

        # Registration number and status MUST remain untouched
        self.assertEqual(self.hosp_alpha.registration_number, "REG-ALPHA-001")
        self.assertEqual(self.hosp_alpha.status, Hospital.Status.ACTIVE)
        # Permitted name change did apply
        self.assertEqual(self.hosp_alpha.name, "Valid Name Change")

    def test_hospital_admin_put_updates_fields(self):
        """Hospital admin can update permitted fields via PUT,
        protected fields stay unchanged and hospital ID remains unchanged."""
        self.client.force_login(self.user_admin_alpha)
        original_id = self.hosp_alpha.id
        payload = {
            "id": str(uuid.uuid4()),                     # must be ignored
            "registration_number": "HACKED-REG-999",    # must be ignored
            "status": "suspended",                      # must be ignored
            "name": "PUT Updated Name",
            "address": "200 New Address",
            "phone": "+10000000111",
            "email": "put.contact@alpha.com",
            "timezone": "Asia/Dhaka",
        }
        res = self.client.put(
            "/api/admin/hospital-profile/",
            payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hosp_alpha.id),
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        # ‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑‑
        self.hosp_alpha.refresh_from_db()
        # permitted fields were updated
        self.assertEqual(self.hosp_alpha.name, "PUT Updated Name")
        self.assertEqual(self.hosp_alpha.address, "200 New Address")
        self.assertEqual(self.hosp_alpha.phone, "+10000000111")
        self.assertEqual(self.hosp_alpha.email, "put.contact@alpha.com")
        # protected fields must remain unchanged
        self.assertEqual(self.hosp_alpha.registration_number, "REG-ALPHA-001")
        self.assertEqual(self.hosp_alpha.status, Hospital.Status.ACTIVE)
        # hospital ID must stay the same
        self.assertEqual(self.hosp_alpha.id, original_id)


class InitialHospitalAdminProvisioningTests(TestCase):
    """Tests for Platform Super Admin initial Hospital Admin provisioning."""

    def setUp(self):
        self.client = APIClient()
        self.super_user = User.objects.create_superuser(
            email="super.p1@hms.local",
            password="StrongPassword123!",
            first_name="Super",
            last_name="Admin",
        )
        self.hosp_existing = Hospital.objects.create(
            registration_number="REG-P1-EXIST",
            name="Existing Admin Hospital",
            address="Dhaka",
            phone="+8801700000101",
            email="exist@hms.local",
            status=Hospital.Status.ACTIVE,
        )
        self.existing_admin_user = User.objects.create_user(
            email="existing.admin@hms.local",
            phone="+8801700000102",
            password="StrongPassword123!",
            first_name="Exist",
            last_name="Admin",
        )
        Employee.objects.create(
            user=self.existing_admin_user,
            hospital=self.hosp_existing,
            employee_id="ADM-EXIST-01",
            designation="Hospital Admin",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        self.hosp_fresh = Hospital.objects.create(
            registration_number="REG-P1-FRESH",
            name="Fresh Hospital",
            address="Dhaka",
            phone="+8801700000103",
            email="fresh@hms.local",
            status=Hospital.Status.ACTIVE,
        )
        self.hosp_suspended = Hospital.objects.create(
            registration_number="REG-P1-SUSP",
            name="Suspended Hospital",
            address="Dhaka",
            phone="+8801700000104",
            email="susp@hms.local",
            status=Hospital.Status.SUSPENDED,
        )

    def test_authorization_requires_super_admin(self):
        url = f"/api/platform/hospitals/{self.hosp_fresh.id}/assign-admin/"
        payload = {
            "first_name": "New",
            "last_name": "Admin",
            "email": "new.admin@fresh.org",
            "password": "StrongPassword123!",
            "employee_id": "ADM-001",
        }
        # Anonymous -> 403
        res_anon = self.client.post(url, payload, format="json")
        self.assertEqual(res_anon.status_code, status.HTTP_403_FORBIDDEN)

        # Existing Hospital Admin -> 403
        self.client.force_login(self.existing_admin_user)
        res_admin = self.client.post(url, payload, format="json")
        self.assertEqual(res_admin.status_code, status.HTTP_403_FORBIDDEN)

    def test_super_admin_provisions_initial_admin_and_can_onboard_staff(self):
        self.client.force_login(self.super_user)
        url = f"/api/platform/hospitals/{self.hosp_fresh.id}/assign-admin/"
        payload = {
            "first_name": "Farhana",
            "last_name": "Rahman",
            "email": "Farhana.Admin@Fresh.org",
            "phone": "+8801700000201",
            "password": "StrongPassword123!",
            "employee_id": "ADM-FRESH-01",
            "designation": "Chief Hospital Admin",
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertNotIn("password", str(res.data))
        self.assertEqual(res.data["employee"]["role"], EmployeeRole.HOSPITAL_ADMIN)
        self.assertEqual(res.data["employee"]["approval_status"], ApprovalStatus.APPROVED)
        self.assertEqual(res.data["employee"]["employment_status"], EmploymentStatus.ACTIVE)

        created_user = User.objects.get(email="farhana.admin@fresh.org")
        self.assertFalse(created_user.is_superuser)
        self.assertFalse(created_user.is_staff)
        self.assertTrue(created_user.check_password("StrongPassword123!"))

        # Provisioned Hospital Admin can log in and onboard normal staff
        self.client.force_login(created_user)
        onboard_res = self.client.post(
            "/api/employees/onboard/",
            {
                "first_name": "Staff",
                "last_name": "Member",
                "email": "rec.fresh@fresh.org",
                "password": "StrongPassword123!",
                "employee_id": "REC-001",
                "designation": "Front Desk",
                "role": EmployeeRole.RECEPTIONIST,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hosp_fresh.id),
        )
        self.assertEqual(onboard_res.status_code, status.HTTP_201_CREATED, onboard_res.data)

        # Normal onboarding still blocks hospital_admin role
        blocked_res = self.client.post(
            "/api/employees/onboard/",
            {
                "first_name": "Escalated",
                "last_name": "Admin",
                "email": "escalated@fresh.org",
                "password": "StrongPassword123!",
                "employee_id": "ADM-ESC-01",
                "designation": "Admin",
                "role": EmployeeRole.HOSPITAL_ADMIN,
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hosp_fresh.id),
        )
        self.assertEqual(blocked_res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_suspended_hospital_allows_initial_admin_provisioning(self):
        self.client.force_login(self.super_user)
        res = self.client.post(
            f"/api/platform/hospitals/{self.hosp_suspended.id}/assign-admin/",
            {
                "first_name": "Susp",
                "last_name": "Admin",
                "phone": "+8801700000202",
                "password": "StrongPassword123!",
                "employee_id": "ADM-SUSP-01",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)

    def test_rejects_if_any_hospital_admin_record_exists(self):
        # Even a pending/terminated HOSPITAL_ADMIN record blocks initial provisioning
        pending_user = User.objects.create_user(
            email="pending.adm@hms.local",
            password="StrongPassword123!",
        )
        Employee.objects.create(
            user=pending_user,
            hospital=self.hosp_fresh,
            employee_id="ADM-PEND-01",
            designation="Pending Admin",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.PENDING,
            employment_status=EmploymentStatus.TERMINATED,
        )
        self.client.force_login(self.super_user)
        res = self.client.post(
            f"/api/platform/hospitals/{self.hosp_fresh.id}/assign-admin/",
            {
                "first_name": "Second",
                "email": "second.admin@fresh.org",
                "password": "StrongPassword123!",
                "employee_id": "ADM-002",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_rejects_duplicate_user_and_invalid_inputs(self):
        self.client.force_login(self.super_user)
        url = f"/api/platform/hospitals/{self.hosp_fresh.id}/assign-admin/"

        # Missing email and phone
        res_no_contact = self.client.post(
            url,
            {
                "first_name": "NoContact",
                "password": "StrongPassword123!",
                "employee_id": "ADM-NC-01",
            },
            format="json",
        )
        self.assertEqual(res_no_contact.status_code, status.HTTP_400_BAD_REQUEST)

        # Duplicate normalized email (must not auto-link existing user)
        res_dup_email = self.client.post(
            url,
            {
                "first_name": "DupEmail",
                "email": "EXISTING.ADMIN@HMS.LOCAL",
                "password": "StrongPassword123!",
                "employee_id": "ADM-DE-01",
            },
            format="json",
        )
        self.assertEqual(res_dup_email.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", res_dup_email.data)

        # Duplicate phone
        res_dup_phone = self.client.post(
            url,
            {
                "first_name": "DupPhone",
                "phone": "+8801700000102",
                "password": "StrongPassword123!",
                "employee_id": "ADM-DP-01",
            },
            format="json",
        )
        self.assertEqual(res_dup_phone.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("phone", res_dup_phone.data)

        # Weak password
        res_weak_pw = self.client.post(
            url,
            {
                "first_name": "Weak",
                "email": "weak@fresh.org",
                "password": "123",
                "employee_id": "ADM-WP-01",
            },
            format="json",
        )
        self.assertEqual(res_weak_pw.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password", res_weak_pw.data)

    def test_l1_platform_hospital_delete_disabled(self):
        self.client.force_login(self.super_user)
        res = self.client.delete(f"/api/platform/hospitals/{self.hosp_fresh.id}/")
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertTrue(Hospital.objects.filter(id=self.hosp_fresh.id).exists())
