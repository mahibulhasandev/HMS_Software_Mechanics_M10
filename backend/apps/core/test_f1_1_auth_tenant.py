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


class PhaseF11AuthAndTenantTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-F11-A",
            name="F1.1 Hospital A",
            address="Dhaka",
            phone="01790000001",
        )
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-F11-B",
            name="F1.1 Hospital B",
            address="Sylhet",
            phone="01790000002",
        )
        cls.dept_a = Department.objects.create(
            hospital=cls.hospital_a,
            name="Clinical A",
            department_type=DepartmentType.CLINICAL,
        )

        cls.superuser = User.objects.create_superuser(
            email="super.f11@hms.org",
            password="Password123!",
            first_name="Super",
            last_name="Admin",
        )
        cls.staff_user = User.objects.create_user(
            email="staff.f11@hms.org",
            phone="+8801790000010",
            password="Password123!",
            first_name="Hospital",
            last_name="AdminA",
        )
        cls.staff_emp = Employee.objects.create(
            user=cls.staff_user,
            hospital=cls.hospital_a,
            department=cls.dept_a,
            employee_id="EMP-F11-A",
            designation="Hospital Admin",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

    def test_csrf_login_email_phone_me_and_logout_flow(self):
        client = APIClient(enforce_csrf_checks=True)

        # 1. Initialize CSRF cookie
        csrf_res = client.get("/api/auth/csrf/")
        self.assertEqual(csrf_res.status_code, status.HTTP_200_OK)
        csrf_token = csrf_res.cookies["csrftoken"].value
        self.assertTrue(csrf_token)

        # 2. Invalid credentials rejected
        bad_res = client.post(
            "/api/auth/login/",
            {"identifier": "staff.f11@hms.org", "password": "WrongPassword!"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(bad_res.status_code, status.HTTP_400_BAD_REQUEST)

        # 3. Valid email login succeeds
        login_res = client.post(
            "/api/auth/login/",
            {"identifier": "staff.f11@hms.org", "password": "Password123!"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)
        self.assertFalse(login_res.data["user"]["is_superuser"])
        self.assertEqual(len(login_res.data["employments"]), 1)
        self.assertEqual(
            str(login_res.data["employments"][0]["id"]),
            str(self.staff_emp.id),
        )
        self.assertEqual(
            str(login_res.data["employments"][0]["hospital_id"]),
            str(self.hospital_a.id),
        )

        # 4. /api/auth/me/ restores user and employments
        me_res = client.get("/api/auth/me/")
        self.assertEqual(me_res.status_code, status.HTTP_200_OK)
        self.assertEqual(me_res.data["user"]["email"], "staff.f11@hms.org")
        self.assertEqual(len(me_res.data["employments"]), 1)

        # 5. Logout invalidates session
        csrf_after_login = client.cookies.get("csrftoken").value if client.cookies.get("csrftoken") else csrf_token
        logout_res = client.post(
            "/api/auth/logout/",
            HTTP_X_CSRFTOKEN=csrf_after_login,
        )
        self.assertEqual(logout_res.status_code, status.HTTP_200_OK)
        self.assertIn(client.get("/api/auth/me/").status_code, (401, 403))

        # 6. Phone login also succeeds
        csrf_res2 = client.get("/api/auth/csrf/")
        phone_res = client.post(
            "/api/auth/login/",
            {"identifier": "+8801790000010", "password": "Password123!"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_res2.cookies["csrftoken"].value,
        )
        self.assertEqual(phone_res.status_code, status.HTTP_200_OK)

    def test_platform_superadmin_and_cross_hospital_isolation(self):
        # Staff user cannot access platform hospitals or spoof Hospital B via X-Hospital-ID
        staff_client = APIClient()
        staff_client.force_authenticate(user=self.staff_user)

        self.assertEqual(staff_client.get("/api/platform/hospitals/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            staff_client.get(
                "/api/admin/hospital-profile/",
                HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
            ).status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            staff_client.get(
                "/api/admin/hospital-profile/",
                HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            staff_client.get(
                "/api/patients/",
                HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            staff_client.get(
                "/api/clinic/doctor-queue/",
                HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Superuser has is_superuser=True and can access platform hospitals
        super_client = APIClient()
        super_client.force_authenticate(user=self.superuser)
        me_super = super_client.get("/api/auth/me/")
        self.assertEqual(me_super.status_code, status.HTTP_200_OK)
        self.assertTrue(me_super.data["user"]["is_superuser"])
        self.assertEqual(super_client.get("/api/platform/hospitals/").status_code, status.HTTP_200_OK)
