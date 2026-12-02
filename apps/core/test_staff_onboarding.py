from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.core.models import (
    ApprovalStatus,
    Department,
    DepartmentType,
    Employee,
    EmployeeRole,
    EmploymentStatus,
)
from apps.hospitals.models import Hospital

User = get_user_model()


class StaffOnboardingAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-ONB-A",
            name="Onboarding Hospital A",
            address="Dhaka",
            phone="01766000001",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-ONB-B",
            name="Onboarding Hospital B",
            address="Sylhet",
            phone="01766000002",
        )
        cls.dept_clin_a = Department.objects.create(
            hospital=cls.hospital_a,
            name="Clinical A",
            department_type=DepartmentType.CLINICAL,
        )
        cls.dept_acc_a = Department.objects.create(
            hospital=cls.hospital_a,
            name="Accounting A",
            department_type=DepartmentType.ACCOUNTING,
        )
        cls.dept_clin_b = Department.objects.create(
            hospital=cls.hospital_b,
            name="Clinical B",
            department_type=DepartmentType.CLINICAL,
        )

        cls.admin_user_a = User.objects.create_user(email="admin.onb@a.org", password="Password123!")
        cls.admin_emp_a = Employee.objects.create(
            user=cls.admin_user_a,
            hospital=cls.hospital_a,
            employee_id="ADM-ONB-A",
            designation="Hospital Admin",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        cls.doc_user_a = User.objects.create_user(email="doc.onb@a.org", password="Password123!")
        cls.doc_emp_a = Employee.objects.create(
            user=cls.doc_user_a,
            hospital=cls.hospital_a,
            department=cls.dept_clin_a,
            employee_id="DOC-ONB-A",
            designation="Doctor",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

    def setUp(self):
        self.client = APIClient()

    def test_successful_staff_onboarding_and_login(self):
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        self.client.force_authenticate(user=self.admin_user_a)

        res = self.client.post(
            "/api/employees/onboard/",
            {
                "first_name": "Nusrat",
                "last_name": "Jahan",
                "email": "nusrat.doc@a.org",
                "phone": "+8801766000055",
                "password": "StrongStaffPassword123!",
                "employee_id": "DOC-ONB-002",
                "designation": "Consultant Physician",
                "role": EmployeeRole.DOCTOR,
                "department": str(self.dept_clin_a.id),
            },
            format="json",
            **headers,
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)

        emp_data = res.data["employee"]
        self.assertEqual(emp_data["hospital"], self.hospital_a.id)
        self.assertEqual(emp_data["role"], EmployeeRole.DOCTOR)
        self.assertEqual(emp_data["approval_status"], ApprovalStatus.APPROVED)
        self.assertEqual(emp_data["approved_by"], self.admin_emp_a.id)
        self.assertNotIn("password", str(res.data).lower())

        created_user = User.objects.get(email="nusrat.doc@a.org")
        self.assertFalse(created_user.is_superuser)
        self.assertFalse(created_user.is_staff)
        self.assertTrue(created_user.check_password("StrongStaffPassword123!"))

        # Verify onboarded user can log in via /api/auth/login/
        anon_client = APIClient()
        login_res = anon_client.post(
            "/api/auth/login/",
            {"identifier": "nusrat.doc@a.org", "password": "StrongStaffPassword123!"},
            format="json",
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(login_res.data["employments"]), 1)

    def test_pending_approval_onboarding_when_auto_approve_false(self):
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        self.client.force_authenticate(user=self.admin_user_a)

        res = self.client.post(
            "/api/employees/onboard/",
            {
                "first_name": "Pending",
                "last_name": "Accountant",
                "email": "pending.acc@a.org",
                "password": "StrongStaffPassword123!",
                "employee_id": "ACC-ONB-001",
                "designation": "Junior Accountant",
                "role": EmployeeRole.ACCOUNTANT,
                "department": str(self.dept_acc_a.id),
                "auto_approve": False,
            },
            format="json",
            **headers,
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(res.data["employee"]["approval_status"], ApprovalStatus.PENDING)
        self.assertIsNone(res.data["employee"]["approved_by"])

    def test_unauthorized_and_cross_hospital_access_rejected(self):
        # Unauthenticated rejected
        self.assertIn(
            self.client.post(
                "/api/employees/onboard/",
                {},
                format="json",
                HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
            ).status_code,
            (401, 403),
        )

        # Non-admin staff (Doctor) rejected
        self.client.force_authenticate(user=self.doc_user_a)
        self.assertEqual(
            self.client.post(
                "/api/employees/onboard/",
                {
                    "email": "unauth@a.org",
                    "password": "StrongStaffPassword123!",
                    "employee_id": "DOC-UNAUTH",
                    "designation": "Doctor",
                    "role": EmployeeRole.DOCTOR,
                },
                format="json",
                HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Hospital A admin cannot onboard into Hospital B
        self.client.force_authenticate(user=self.admin_user_a)
        self.assertEqual(
            self.client.post(
                "/api/employees/onboard/",
                {
                    "email": "cross@b.org",
                    "password": "StrongStaffPassword123!",
                    "employee_id": "DOC-CROSS",
                    "designation": "Doctor",
                    "role": EmployeeRole.DOCTOR,
                },
                format="json",
                HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Hospital A admin cannot assign Hospital B's department
        self.assertEqual(
            self.client.post(
                "/api/employees/onboard/",
                {
                    "email": "crossdept@a.org",
                    "password": "StrongStaffPassword123!",
                    "employee_id": "DOC-CROSS-D",
                    "designation": "Doctor",
                    "role": EmployeeRole.DOCTOR,
                    "department": str(self.dept_clin_b.id),
                },
                format="json",
                HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_duplicate_accounts_privilege_escalation_and_invalid_roles_rejected(self):
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        self.client.force_authenticate(user=self.admin_user_a)

        # Duplicate email rejected
        self.assertEqual(
            self.client.post(
                "/api/employees/onboard/",
                {
                    "email": "doc.onb@a.org",
                    "password": "StrongStaffPassword123!",
                    "employee_id": "DOC-DUP-EMAIL",
                    "designation": "Doctor",
                    "role": EmployeeRole.DOCTOR,
                },
                format="json",
                **headers,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Duplicate employee_id rejected (and no orphan user created)
        self.assertEqual(
            self.client.post(
                "/api/employees/onboard/",
                {
                    "email": "orphan.check@a.org",
                    "password": "StrongStaffPassword123!",
                    "employee_id": "DOC-ONB-A",
                    "designation": "Doctor",
                    "role": EmployeeRole.DOCTOR,
                },
                format="json",
                **headers,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertFalse(User.objects.filter(email="orphan.check@a.org").exists())

        # Assigning hospital_admin rejected
        self.assertEqual(
            self.client.post(
                "/api/employees/onboard/",
                {
                    "email": "esc.admin@a.org",
                    "password": "StrongStaffPassword123!",
                    "employee_id": "ADM-ESC",
                    "designation": "Admin",
                    "role": EmployeeRole.HOSPITAL_ADMIN,
                },
                format="json",
                **headers,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Invalid role rejected
        self.assertEqual(
            self.client.post(
                "/api/employees/onboard/",
                {
                    "email": "badrole@a.org",
                    "password": "StrongStaffPassword123!",
                    "employee_id": "BAD-ROLE",
                    "designation": "Unknown",
                    "role": "super_hacker",
                },
                format="json",
                **headers,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Role-department mismatch rejected (Accountant in Clinical department)
        self.assertEqual(
            self.client.post(
                "/api/employees/onboard/",
                {
                    "email": "mismatch@a.org",
                    "password": "StrongStaffPassword123!",
                    "employee_id": "ACC-MISMATCH",
                    "designation": "Accountant",
                    "role": EmployeeRole.ACCOUNTANT,
                    "department": str(self.dept_clin_a.id),
                },
                format="json",
                **headers,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
