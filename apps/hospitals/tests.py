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
        """Hospital admin can update permitted fields via PUT, protected fields stay unchanged."""
        self.client.force_login(self.user_admin_alpha)
        payload = {
            "id": str(uuid.uuid4()),
            "registration_number": "HACKED-REG-999",
            "status": "suspended",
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
        self.hosp_alpha.refresh_from_db()
        self.assertEqual(self.hosp_alpha.name, "PUT Updated Name")
        self.assertEqual(self.hosp_alpha.address, "200 New Address")
        self.assertEqual(self.hosp_alpha.phone, "+10000000111")
        self.assertEqual(self.hosp_alpha.email, "put.contact@alpha.com")
        # Protected fields must remain unchanged
        self.assertEqual(self.hosp_alpha.registration_number, "REG-ALPHA-001")
        self.assertEqual(self.hosp_alpha.status, Hospital.Status.ACTIVE)
