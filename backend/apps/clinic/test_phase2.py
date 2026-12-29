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
from apps.patients.models import Patient
from apps.clinic.models import DoctorSchedule, Appointment

User = get_user_model()


class ClinicPhase2SchedulingAndAppointmentTests(TestCase):
    """
    Phase 2: Scheduling & Appointment Engine Tests:
    1. DoctorSchedule CRUD & Permissions (Admin & Doctor can manage, Receptionist read-only).
    2. DoctorSchedule Invalid working hours rejection (end_time <= start_time).
    3. DoctorSchedule Overlap prevention (same weekday, same doctor, overlapping time/date).
    4. Doctor Availability endpoint (available-slots generation, capacity tracking, exclusion of booked slots).
    5. Appointment Creation via Receptionist and Admin.
    6. Doctor cannot book appointment for patients (only Receptionist/Admin).
    7. Concurrency / Double-booking prevention (exceeding max_patients capacity rejected).
    8. Doctor appointment visibility scoping (doctor only sees their assigned appointments).
    9. Cross-hospital access prevention (spoofed header or mismatch rejected).
    10. Invalid appointment status transitions rejected (e.g. Completed -> Pending, Cancelled -> Confirmed).
    """

    @classmethod
    def setUpTestData(cls):
        # Hospital A
        cls.hospital_a = Hospital.objects.create(
            registration_number="HOSP-CLN-P2A",
            name="Alpha Memorial Hospital",
            address="Dhaka",
            phone="01711111111",
        )
        # Hospital B
        cls.hospital_b = Hospital.objects.create(
            registration_number="HOSP-CLN-P2B",
            name="Beta General Hospital",
            address="Chittagong",
            phone="01722222222",
        )

        # Users and Employees for Hospital A
        cls.user_admin = User.objects.create_user(
            email="admin.p2@example.com",
            password="AdminPassword123!",
        )
        cls.emp_admin = Employee.objects.create(
            user=cls.user_admin,
            hospital=cls.hospital_a,
            employee_id="ADM-P2-01",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        cls.user_rec = User.objects.create_user(
            email="rec.p2@example.com",
            password="RecPassword123!",
        )
        cls.emp_rec = Employee.objects.create(
            user=cls.user_rec,
            hospital=cls.hospital_a,
            employee_id="REC-P2-01",
            role=EmployeeRole.RECEPTIONIST,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        cls.user_doc1 = User.objects.create_user(
            email="doc1.p2@example.com",
            password="DocPassword123!",
        )
        cls.emp_doc1 = Employee.objects.create(
            user=cls.user_doc1,
            hospital=cls.hospital_a,
            employee_id="DOC-P2-01",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        cls.user_doc2 = User.objects.create_user(
            email="doc2.p2@example.com",
            password="DocPassword123!",
        )
        cls.emp_doc2 = Employee.objects.create(
            user=cls.user_doc2,
            hospital=cls.hospital_a,
            employee_id="DOC-P2-02",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # Hospital B User
        cls.user_b = User.objects.create_user(
            email="staff.b.p2@example.com",
            password="BetaPassword123!",
        )
        cls.emp_b = Employee.objects.create(
            user=cls.user_b,
            hospital=cls.hospital_b,
            employee_id="ADM-P2-B01",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        # Doctor Departments & Doctors
        cls.dept_cardio = DoctorDepartment.objects.create(
            hospital=cls.hospital_a,
            name="Cardiology",
        )
        cls.doctor1 = Doctor.objects.create(
            hospital=cls.hospital_a,
            department=cls.dept_cardio,
            employee=cls.emp_doc1,
            doctor_code="DOC-A-001",
            first_name="Rahim",
            last_name="Khan",
            gender=Doctor.Gender.MALE,
            phone="+8801700000001",
            status=Doctor.Status.ACTIVE,
        )
        cls.doctor2 = Doctor.objects.create(
            hospital=cls.hospital_a,
            department=cls.dept_cardio,
            employee=cls.emp_doc2,
            doctor_code="DOC-A-002",
            first_name="Fatima",
            last_name="Ali",
            gender=Doctor.Gender.FEMALE,
            phone="+8801700000002",
            status=Doctor.Status.ACTIVE,
        )

        # Patient in Hospital A
        cls.patient1 = Patient.objects.create(
            hospital=cls.hospital_a,
            patient_number="PAT-P2-001",
            first_name="Karim",
            last_name="Uddin",
            gender="male",
            phone="01811111111",
            date_of_birth=datetime.date(1990, 1, 1),
        )
        # Patient in Hospital B
        cls.patient_b = Patient.objects.create(
            hospital=cls.hospital_b,
            patient_number="PAT-P2-B001",
            first_name="Hasan",
            last_name="Mahmud",
            gender="male",
            phone="01822222222",
            date_of_birth=datetime.date(1992, 2, 2),
        )

    def setUp(self):
        self.client = APIClient()

    # ==========================================================
    # 1. DOCTOR SCHEDULE CRUD & VALIDATION
    # ==========================================================

    def test_admin_can_create_doctor_schedule(self):
        """Hospital Admin can successfully create schedule for a hospital doctor."""
        self.client.force_authenticate(user=self.user_admin)
        payload = {
            "hospital": str(self.hospital_a.id),
            "doctor": str(self.doctor1.id),
            "weekday": 0,  # Monday
            "start_time": "09:00:00",
            "end_time": "12:00:00",
            "slot_minutes": 15,
            "max_patients": 1,
            "valid_from": str(timezone.localdate()),
            "is_available": True,
        }
        res = self.client.post(
            "/api/clinic/schedules/",
            data=payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(res.data["weekday"], 0)
        self.assertEqual(res.data["start_time"], "09:00:00")

    def test_doctor_can_create_own_schedule(self):
        """Doctor can create schedule for their own profile."""
        self.client.force_authenticate(user=self.user_doc1)
        payload = {
            "hospital": str(self.hospital_a.id),
            "doctor": str(self.doctor1.id),
            "weekday": 1,  # Tuesday
            "start_time": "14:00:00",
            "end_time": "17:00:00",
            "slot_minutes": 30,
            "max_patients": 2,
            "valid_from": str(timezone.localdate()),
            "is_available": True,
        }
        res = self.client.post(
            "/api/clinic/schedules/",
            data=payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)

    def test_doctor_cannot_create_schedule_for_another_doctor(self):
        """Doctor 1 cannot create or tamper with schedule for Doctor 2."""
        self.client.force_authenticate(user=self.user_doc1)
        payload = {
            "hospital": str(self.hospital_a.id),
            "doctor": str(self.doctor2.id),
            "weekday": 2,
            "start_time": "10:00:00",
            "end_time": "13:00:00",
            "slot_minutes": 15,
            "max_patients": 1,
            "valid_from": str(timezone.localdate()),
        }
        res = self.client.post(
            "/api/clinic/schedules/",
            data=payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_receptionist_cannot_create_schedule(self):
        """Receptionist has read-only access to doctor schedules; creation rejected."""
        self.client.force_authenticate(user=self.user_rec)
        payload = {
            "hospital": str(self.hospital_a.id),
            "doctor": str(self.doctor1.id),
            "weekday": 3,
            "start_time": "09:00:00",
            "end_time": "11:00:00",
            "slot_minutes": 15,
            "valid_from": str(timezone.localdate()),
        }
        res = self.client.post(
            "/api/clinic/schedules/",
            data=payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_invalid_working_hours_rejected(self):
        """end_time <= start_time must be rejected with 400."""
        self.client.force_authenticate(user=self.user_admin)
        payload = {
            "hospital": str(self.hospital_a.id),
            "doctor": str(self.doctor1.id),
            "weekday": 4,
            "start_time": "16:00:00",
            "end_time": "10:00:00",  # Invalid
            "slot_minutes": 15,
            "valid_from": str(timezone.localdate()),
        }
        res = self.client.post(
            "/api/clinic/schedules/",
            data=payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("end_time", res.data)

    def test_schedule_overlap_prevention(self):
        """Creating an overlapping schedule for the same doctor and weekday is rejected."""
        # Create base schedule: Monday 09:00 - 13:00
        DoctorSchedule.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor1,
            weekday=0,
            start_time=datetime.time(9, 0),
            end_time=datetime.time(13, 0),
            slot_minutes=15,
            valid_from=timezone.localdate(),
            is_available=True,
        )

        self.client.force_authenticate(user=self.user_admin)
        # Try overlapping schedule: Monday 11:00 - 15:00
        payload = {
            "hospital": str(self.hospital_a.id),
            "doctor": str(self.doctor1.id),
            "weekday": 0,
            "start_time": "11:00:00",
            "end_time": "15:00:00",
            "slot_minutes": 30,
            "valid_from": str(timezone.localdate()),
        }
        res = self.client.post(
            "/api/clinic/schedules/",
            data=payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("non_field_errors", res.data)

    # ==========================================================
    # 2. DOCTOR AVAILABILITY ENGINE
    # ==========================================================

    def test_doctor_availability_slots_generation(self):
        """GET /api/clinic/doctors/{id}/available-slots/ returns correct available slots."""
        # Schedule: Monday (weekday=0) 10:00 - 11:00 (15 min slots = 4 slots: 10:00, 10:15, 10:30, 10:45)
        today = timezone.localdate()
        # Find next Monday
        days_ahead = 0 - today.weekday()
        if days_ahead <= 0:
            days_ahead += 7
        next_monday = today + datetime.timedelta(days=days_ahead)

        DoctorSchedule.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor1,
            weekday=0,
            start_time=datetime.time(10, 0),
            end_time=datetime.time(11, 0),
            slot_minutes=15,
            max_patients=1,
            valid_from=today,
            is_available=True,
        )

        # Pre-book 1 slot at 10:15
        Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor1,
            patient=self.patient1,
            appointment_date=next_monday,
            appointment_time=datetime.time(10, 15),
            status=Appointment.Status.CONFIRMED,
        )

        self.client.force_authenticate(user=self.user_rec)
        url = f"/api/clinic/doctors/{self.doctor1.id}/available-slots/?date={next_monday.isoformat()}"
        res = self.client.get(url, HTTP_X_HOSPITAL_ID=str(self.hospital_a.id))

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["total_available_slots"], 3)  # 4 slots - 1 booked = 3
        slot_times = [s["time"] for s in res.data["available_slots"]]
        self.assertIn("10:00:00", slot_times)
        self.assertNotIn("10:15:00", slot_times)  # Excluded because booked
        self.assertIn("10:30:00", slot_times)
        self.assertIn("10:45:00", slot_times)

    # ==========================================================
    # 3. APPOINTMENT BOOKING & CONCURRENCY
    # ==========================================================

    def test_receptionist_can_book_appointment(self):
        """Receptionist can book appointment for patient with active doctor."""
        tomorrow = timezone.localdate() + datetime.timedelta(days=1)
        weekday = tomorrow.weekday()

        DoctorSchedule.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor1,
            weekday=weekday,
            start_time=datetime.time(9, 0),
            end_time=datetime.time(12, 0),
            slot_minutes=15,
            max_patients=1,
            valid_from=timezone.localdate(),
        )

        self.client.force_authenticate(user=self.user_rec)
        payload = {
            "hospital": str(self.hospital_a.id),
            "doctor": str(self.doctor1.id),
            "patient": str(self.patient1.id),
            "appointment_date": str(tomorrow),
            "appointment_time": "09:15:00",
            "booking_source": "reception",
            "reason": "Chest pain",
        }
        res = self.client.post(
            "/api/clinic/appointments/",
            data=payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(res.data["status"], "pending")

    def test_doctor_cannot_book_appointment(self):
        """Doctor cannot book appointments (receptionist/admin duty)."""
        tomorrow = timezone.localdate() + datetime.timedelta(days=1)
        self.client.force_authenticate(user=self.user_doc1)
        payload = {
            "hospital": str(self.hospital_a.id),
            "doctor": str(self.doctor1.id),
            "patient": str(self.patient1.id),
            "appointment_date": str(tomorrow),
            "appointment_time": "10:00:00",
        }
        res = self.client.post(
            "/api/clinic/appointments/",
            data=payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_double_booking_prevention(self):
        """Booking the same slot beyond schedule capacity is rejected."""
        tomorrow = timezone.localdate() + datetime.timedelta(days=1)
        weekday = tomorrow.weekday()

        # Capacity max_patients = 1
        DoctorSchedule.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor1,
            weekday=weekday,
            start_time=datetime.time(9, 0),
            end_time=datetime.time(12, 0),
            slot_minutes=15,
            max_patients=1,
            valid_from=timezone.localdate(),
        )

        # First booking succeeds
        Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor1,
            patient=self.patient1,
            appointment_date=tomorrow,
            appointment_time=datetime.time(9, 30),
            status=Appointment.Status.CONFIRMED,
        )

        # Second booking for same doctor/date/time must fail
        self.client.force_authenticate(user=self.user_rec)
        payload = {
            "hospital": str(self.hospital_a.id),
            "doctor": str(self.doctor1.id),
            "patient": str(self.patient1.id),
            "appointment_date": str(tomorrow),
            "appointment_time": "09:30:00",
            "booking_source": "phone",
        }
        res = self.client.post(
            "/api/clinic/appointments/",
            data=payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("appointment_time", res.data)

    def test_doctor_sees_only_assigned_appointments(self):
        """Doctor 1 sees only appointments assigned to Doctor 1, not Doctor 2."""
        tomorrow = timezone.localdate() + datetime.timedelta(days=1)

        # Appointment for Doctor 1
        app1 = Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor1,
            patient=self.patient1,
            appointment_date=tomorrow,
            appointment_time=datetime.time(10, 0),
            status=Appointment.Status.CONFIRMED,
        )
        # Appointment for Doctor 2
        app2 = Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor2,
            patient=self.patient1,
            appointment_date=tomorrow,
            appointment_time=datetime.time(11, 0),
            status=Appointment.Status.CONFIRMED,
        )

        self.client.force_authenticate(user=self.user_doc1)
        res = self.client.get(
            "/api/clinic/appointments/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        results = res.data.get("results", res.data) if isinstance(res.data, dict) else res.data
        ids = [item["id"] for item in results]
        self.assertIn(str(app1.id), ids)
        self.assertNotIn(str(app2.id), ids)

    def test_cross_hospital_access_prevention(self):
        """Staff from Hospital B cannot view or book appointments in Hospital A."""
        self.client.force_authenticate(user=self.user_b)
        res = self.client.get(
            "/api/clinic/appointments/",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_cross_hospital_patient_doctor_mismatch_rejected(self):
        """Booking appointment with Patient B in Hospital A is rejected."""
        tomorrow = timezone.localdate() + datetime.timedelta(days=1)
        self.client.force_authenticate(user=self.user_admin)
        payload = {
            "hospital": str(self.hospital_a.id),
            "doctor": str(self.doctor1.id),
            "patient": str(self.patient_b.id),  # Belongs to Hospital B
            "appointment_date": str(tomorrow),
            "appointment_time": "10:00:00",
        }
        res = self.client.post(
            "/api/clinic/appointments/",
            data=payload,
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("patient", res.data)

    def test_invalid_status_transitions_rejected(self):
        """Invalid transitions like completed -> pending or cancelled -> confirmed are rejected."""
        tomorrow = timezone.localdate() + datetime.timedelta(days=1)
        app = Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor1,
            patient=self.patient1,
            appointment_date=tomorrow,
            appointment_time=datetime.time(10, 0),
            status=Appointment.Status.COMPLETED,
        )

        self.client.force_authenticate(user=self.user_admin)
        # Attempt Completed -> Confirmed
        res = self.client.patch(
            f"/api/clinic/appointments/{app.id}/",
            data={"status": "confirmed"},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("status", res.data)

    def test_cancellation_reason_required_on_cancel(self):
        """Cancelling an appointment requires cancellation_reason and blocks generic PATCH bypass."""
        tomorrow = timezone.localdate() + datetime.timedelta(days=1)
        app = Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor1,
            patient=self.patient1,
            appointment_date=tomorrow,
            appointment_time=datetime.time(10, 0),
            status=Appointment.Status.PENDING,
        )

        self.client.force_authenticate(user=self.user_rec)
        # Generic PATCH bypass must be rejected
        patch_res = self.client.patch(
            f"/api/clinic/appointments/{app.id}/",
            data={"status": "cancelled", "cancellation_reason": "Trying bypass"},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(patch_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("status", patch_res.data)
        app.refresh_from_db()
        self.assertEqual(app.status, Appointment.Status.PENDING)

        # Dedicated cancel action rejects blank reason
        res = self.client.post(
            f"/api/clinic/appointments/{app.id}/cancel/",
            data={"cancellation_reason": ""},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("cancellation_reason", res.data)

    def test_l2_appointment_cancel_lifecycle_and_coordinated_visit(self):
        from apps.clinic.models import Consultation
        from apps.patients.models import PatientVisit
        from apps.workflow.models import WorkflowInstance

        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        tomorrow = timezone.localdate() + datetime.timedelta(days=1)

        # 1. Valid PENDING cancel by receptionist
        appt_pending = Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor1,
            patient=self.patient1,
            appointment_date=tomorrow,
            appointment_time=datetime.time(11, 0),
            status=Appointment.Status.PENDING,
        )
        self.client.force_authenticate(user=self.user_rec)
        res_pending = self.client.post(
            f"/api/clinic/appointments/{appt_pending.id}/cancel/",
            {"cancellation_reason": "Patient rescheduled"},
            format="json",
            **headers_a,
        )
        self.assertEqual(res_pending.status_code, status.HTTP_200_OK, res_pending.data)
        appt_pending.refresh_from_db()
        self.assertEqual(appt_pending.status, Appointment.Status.CANCELLED)
        self.assertEqual(appt_pending.cancellation_reason, "Patient rescheduled")

        # 2. Unassigned doctor denied; assigned doctor allowed for CONFIRMED
        appt_conf = Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor1,
            patient=self.patient1,
            appointment_date=tomorrow,
            appointment_time=datetime.time(11, 30),
            status=Appointment.Status.CONFIRMED,
        )
        self.client.force_authenticate(user=self.user_doc2)
        unassigned_res = self.client.post(
            f"/api/clinic/appointments/{appt_conf.id}/cancel/",
            {"cancellation_reason": "Wrong doctor"},
            format="json",
            **headers_a,
        )
        self.assertEqual(unassigned_res.status_code, status.HTTP_403_FORBIDDEN)

        # Cross-hospital header rejected
        cross_res = self.client.post(
            f"/api/clinic/appointments/{appt_conf.id}/cancel/",
            {"cancellation_reason": "Cross hospital"},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hospital_b.id),
        )
        self.assertIn(cross_res.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))

        self.client.force_authenticate(user=self.user_doc1)
        doc1_res = self.client.post(
            f"/api/clinic/appointments/{appt_conf.id}/cancel/",
            {"cancellation_reason": "Doctor unavailable"},
            format="json",
            **headers_a,
        )
        self.assertEqual(doc1_res.status_code, status.HTTP_200_OK, doc1_res.data)
        appt_conf.refresh_from_db()
        self.assertEqual(appt_conf.status, Appointment.Status.CANCELLED)

        # 3. CHECKED_IN cancel coordinates PatientVisit & WorkflowInstance cancellation
        appt_ci = Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor1,
            patient=self.patient1,
            appointment_date=tomorrow,
            appointment_time=datetime.time(12, 0),
            status=Appointment.Status.CONFIRMED,
        )
        self.client.force_authenticate(user=self.user_rec)
        ci_res = self.client.post(
            f"/api/clinic/appointments/{appt_ci.id}/check-in/",
            format="json",
            **headers_a,
        )
        self.assertEqual(ci_res.status_code, status.HTTP_200_OK, ci_res.data)
        appt_ci.refresh_from_db()
        visit_ci = appt_ci.patient_visit
        wf_ci = WorkflowInstance.objects.get(patient_visit=visit_ci)

        canc_ci = self.client.post(
            f"/api/clinic/appointments/{appt_ci.id}/cancel/",
            {"cancellation_reason": "Patient walked out before consult"},
            format="json",
            **headers_a,
        )
        self.assertEqual(canc_ci.status_code, status.HTTP_200_OK, canc_ci.data)
        appt_ci.refresh_from_db()
        visit_ci.refresh_from_db()
        wf_ci.refresh_from_db()
        self.assertEqual(appt_ci.status, Appointment.Status.CANCELLED)
        self.assertEqual(visit_ci.status, PatientVisit.Status.CANCELLED)
        self.assertEqual(visit_ci.cancellation_reason, "Patient walked out before consult")
        self.assertEqual(wf_ci.status, WorkflowInstance.Status.CANCELLED)

        # 4. CHECKED_IN cancel blocked once consultation has started
        appt_started = Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor1,
            patient=self.patient1,
            appointment_date=tomorrow,
            appointment_time=datetime.time(12, 30),
            status=Appointment.Status.CONFIRMED,
        )
        ci2 = self.client.post(
            f"/api/clinic/appointments/{appt_started.id}/check-in/",
            format="json",
            **headers_a,
        )
        self.assertEqual(ci2.status_code, status.HTTP_200_OK, ci2.data)
        appt_started.refresh_from_db()
        visit_started = appt_started.patient_visit
        Consultation.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor1,
            patient_visit=visit_started,
            status=Consultation.Status.IN_PROGRESS,
        )
        blocked_res = self.client.post(
            f"/api/clinic/appointments/{appt_started.id}/cancel/",
            {"cancellation_reason": "Attempt after consult started"},
            format="json",
            **headers_a,
        )
        self.assertEqual(blocked_res.status_code, status.HTTP_400_BAD_REQUEST)
        appt_started.refresh_from_db()
        visit_started.refresh_from_db()
        self.assertEqual(appt_started.status, Appointment.Status.CHECKED_IN)
        self.assertEqual(visit_started.status, PatientVisit.Status.REGISTERED)

    def test_l2_6_appointment_create_cancelled_and_non_string_reason_rejected(self):
        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        tomorrow = timezone.localdate() + datetime.timedelta(days=1)
        self.client.force_authenticate(user=self.user_rec)

        # Cannot create an Appointment directly in CANCELLED status
        create_res = self.client.post(
            "/api/clinic/appointments/",
            {
                "hospital": str(self.hospital_a.id),
                "doctor": str(self.doctor1.id),
                "patient": str(self.patient1.id),
                "appointment_date": str(tomorrow),
                "appointment_time": "14:00:00",
                "status": Appointment.Status.CANCELLED,
            },
            format="json",
            **headers_a,
        )
        self.assertEqual(create_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("status", create_res.data)

        # Non-string / blank cancellation_reason rejected with 400
        appt = Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor1,
            patient=self.patient1,
            appointment_date=tomorrow,
            appointment_time=datetime.time(14, 30),
            status=Appointment.Status.PENDING,
        )
        for bad_reason in (123, ["x"], {}, None, "   "):
            res = self.client.post(
                f"/api/clinic/appointments/{appt.id}/cancel/",
                {"cancellation_reason": bad_reason},
                format="json",
                **headers_a,
            )
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, bad_reason)
            self.assertIn("cancellation_reason", res.data)
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.PENDING)

    def test_l3_9_doctor_queue_and_open_chart_ownership(self):
        from apps.clinic.models import Consultation
        from apps.core.models import DepartmentType
        from apps.patients.models import PatientVisit
        from apps.workflow.models import WorkflowTask
        from apps.workflow.services import WorkflowOrchestrator

        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}

        # Visit 1: task assigned to doc1, consultation owned by doc1
        visit_own = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient1,
            visit_number="VIS-L39-OWN-01",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        cons_doc1 = Consultation.objects.create(
            hospital=self.hospital_a,
            patient_visit=visit_own,
            doctor=self.doctor1,
            status=Consultation.Status.IN_PROGRESS,
        )
        wf_own = WorkflowOrchestrator.ensure_workflow_for_visit(visit_own)
        WorkflowOrchestrator.create_task(
            workflow=wf_own,
            department_type=DepartmentType.CLINICAL,
            task_type=WorkflowTask.TaskType.CONSULTATION,
            idempotency_key=f"consultation:{visit_own.id}",
            title="Doc1 Own Consultation",
            is_required=True,
            assigned_employee=self.emp_doc1,
            reference_model="clinic.Consultation",
            reference_id=cons_doc1.id,
            initial_status=WorkflowTask.Status.IN_PROGRESS,
        )

        # Visit 2: misassigned task pointing to doc1 employee, but consultation owned by doc2
        visit_other = PatientVisit.objects.create(
            hospital=self.hospital_a,
            patient=self.patient1,
            visit_number="VIS-L39-OTH-02",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        cons_doc2 = Consultation.objects.create(
            hospital=self.hospital_a,
            patient_visit=visit_other,
            doctor=self.doctor2,
            status=Consultation.Status.IN_PROGRESS,
        )
        wf_other = WorkflowOrchestrator.ensure_workflow_for_visit(visit_other)
        WorkflowOrchestrator.create_task(
            workflow=wf_other,
            department_type=DepartmentType.CLINICAL,
            task_type=WorkflowTask.TaskType.CONSULTATION,
            idempotency_key=f"consultation:{visit_other.id}",
            title="Misassigned Doc2 Consultation",
            is_required=True,
            assigned_employee=self.emp_doc1,
            reference_model="clinic.Consultation",
            reference_id=cons_doc2.id,
            initial_status=WorkflowTask.Status.IN_PROGRESS,
        )

        self.client.force_authenticate(user=self.user_doc1)

        # 1. Queue exposes ONLY doc1's accessible consultation, hides doc2's
        q_res = self.client.get("/api/clinic/doctor-queue/", **headers_a)
        self.assertEqual(q_res.status_code, status.HTTP_200_OK, q_res.data)
        returned_visit_ids = [row["patient_visit_id"] for row in q_res.data]
        self.assertIn(str(visit_own.id), returned_visit_ids)
        self.assertNotIn(str(visit_other.id), returned_visit_ids)

        # 2. Doc1 CAN open own consultation (200)
        own_res = self.client.get(f"/api/clinic/consultations/{cons_doc1.id}/", **headers_a)
        self.assertEqual(own_res.status_code, status.HTTP_200_OK, own_res.data)

        # 3. Doc1 CANNOT open doc2's consultation (404)
        other_res = self.client.get(f"/api/clinic/consultations/{cons_doc2.id}/", **headers_a)
        self.assertEqual(other_res.status_code, status.HTTP_404_NOT_FOUND)

        # 4. Invalid consultation UUID returns 404 (not 500)
        bad_res = self.client.get("/api/clinic/consultations/not-a-valid-uuid/", **headers_a)
        self.assertEqual(bad_res.status_code, status.HTTP_404_NOT_FOUND)

    def test_l4_1_generic_patch_cannot_checkin_or_complete_appointment(self):
        headers_a = {"HTTP_X_HOSPITAL_ID": str(self.hospital_a.id)}
        tomorrow = timezone.localdate() + datetime.timedelta(days=1)
        self.client.force_authenticate(user=self.user_rec)

        appt_conf = Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor1,
            patient=self.patient1,
            appointment_date=tomorrow,
            appointment_time=datetime.time(14, 0),
            status=Appointment.Status.CONFIRMED,
        )
        res_ci = self.client.patch(
            f"/api/clinic/appointments/{appt_conf.id}/",
            {"status": Appointment.Status.CHECKED_IN},
            format="json",
            **headers_a,
        )
        self.assertEqual(res_ci.status_code, status.HTTP_400_BAD_REQUEST, res_ci.data)
        appt_conf.refresh_from_db()
        self.assertEqual(appt_conf.status, Appointment.Status.CONFIRMED)

        appt_ci = Appointment.objects.create(
            hospital=self.hospital_a,
            doctor=self.doctor1,
            patient=self.patient1,
            appointment_date=tomorrow,
            appointment_time=datetime.time(14, 30),
            status=Appointment.Status.CHECKED_IN,
        )
        res_comp = self.client.patch(
            f"/api/clinic/appointments/{appt_ci.id}/",
            {"status": Appointment.Status.COMPLETED},
            format="json",
            **headers_a,
        )
        self.assertEqual(res_comp.status_code, status.HTTP_400_BAD_REQUEST, res_comp.data)
        appt_ci.refresh_from_db()
        self.assertEqual(appt_ci.status, Appointment.Status.CHECKED_IN)


from django.test import TransactionTestCase


class AppointmentEmptySlotConcurrencyTests(TransactionTestCase):
    """Genuine multithreaded PostgreSQL concurrency test for empty-slot booking."""

    available_apps = [
        "django.contrib.auth",
        "django.contrib.contenttypes",
        "django.contrib.sessions",
        "apps.core",
        "apps.hospitals",
        "apps.doctors",
        "apps.patients",
        "apps.clinic",
        "apps.diagnostic",
        "apps.pharmacy",
        "apps.workflow",
    ]

    def setUp(self):
        self.hospital = Hospital.objects.create(
            name="Concurrency Hospital",
            registration_number=f"REG-CONC-{uuid.uuid4().hex[:8]}",
            address="Dhaka",
            phone="01711119999",
        )
        self.rec_user = User.objects.create_user(
            email=f"rec.conc.{uuid.uuid4().hex[:6]}@hms.test",
            password="Password123!",
            first_name="Rec",
            last_name="Conc",
        )
        Employee.objects.create(
            user=self.rec_user,
            hospital=self.hospital,
            employee_id="REC-CONC-1",
            designation="Receptionist",
            role=EmployeeRole.RECEPTIONIST,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        doc_dept = DoctorDepartment.objects.create(
            hospital=self.hospital,
            name="General",
        )
        self.doctor = Doctor.objects.create(
            hospital=self.hospital,
            department=doc_dept,
            doctor_code="DOC-CONC-1",
            first_name="Doc",
            last_name="Conc",
            status=Doctor.Status.ACTIVE,
        )
        self.target_date = timezone.localdate() + datetime.timedelta(days=1)
        self.target_time = datetime.time(10, 0)
        DoctorSchedule.objects.create(
            hospital=self.hospital,
            doctor=self.doctor,
            weekday=self.target_date.weekday(),
            start_time=datetime.time(9, 0),
            end_time=datetime.time(13, 0),
            slot_minutes=30,
            max_patients=1,
            valid_from=timezone.localdate(),
            is_available=True,
        )
        self.patients = [
            Patient.objects.create(
                hospital=self.hospital,
                patient_number=f"PAT-CONC-{i}",
                first_name="P",
                last_name=str(i),
                gender="male",
                phone=f"017100000{i}",
            )
            for i in range(4)
        ]

    def test_concurrent_empty_slot_bookings_allow_only_one(self):
        import threading
        from concurrent.futures import ThreadPoolExecutor
        from django.db import connections

        barrier = threading.Barrier(len(self.patients))
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital.id)}

        def book(patient_id):
            client = APIClient()
            client.force_authenticate(user=self.rec_user)
            try:
                barrier.wait(timeout=10)
                resp = client.post(
                    "/api/clinic/appointments/",
                    {
                        "hospital": str(self.hospital.id),
                        "doctor": str(self.doctor.id),
                        "patient": str(patient_id),
                        "appointment_date": self.target_date.isoformat(),
                        "appointment_time": self.target_time.strftime("%H:%M:%S"),
                    },
                    format="json",
                    **headers,
                )
                return resp.status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=len(self.patients)) as pool:
            statuses = list(pool.map(book, [p.id for p in self.patients]))

        self.assertEqual(statuses.count(status.HTTP_201_CREATED), 1, f"Statuses: {statuses}")
        self.assertEqual(statuses.count(status.HTTP_400_BAD_REQUEST), len(self.patients) - 1, f"Statuses: {statuses}")
        self.assertEqual(
            Appointment.objects.filter(
                hospital=self.hospital,
                doctor=self.doctor,
                appointment_date=self.target_date,
                appointment_time=self.target_time,
            ).count(),
            1,
        )


class ClinicP0IntegrityTests(TestCase):
    """P0.2 schedule deletion guard and P0.3 PROTECT constraints for clinic records."""

    def setUp(self):
        self.client = APIClient()
        self.hospital = Hospital.objects.create(
            name="Clinic P0 Hospital",
            address="Dhaka",
            phone="01712340010",
            email="p0@clinic.test",
        )
        self.admin_user = User.objects.create_user(
            email="admin@p0clinic.test",
            password="AdminPassword123!",
            first_name="Admin",
            last_name="P0",
        )
        Employee.objects.create(
            user=self.admin_user,
            hospital=self.hospital,
            employee_id="ADM-P0-CL",
            designation="Hospital Admin",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )
        self.dept = DoctorDepartment.objects.create(hospital=self.hospital, name="General P0")
        self.doctor = Doctor.objects.create(
            hospital=self.hospital,
            department=self.dept,
            doctor_code="DOC-P0-CL",
            first_name="Clinic",
            last_name="Doc",
            gender="male",
            phone="01712340011",
        )
        self.patient = Patient.objects.create(
            hospital=self.hospital,
            patient_number="PAT-P0-CL",
            first_name="Test",
            last_name="Patient",
            gender="female",
            phone="01712340012",
        )

    def test_p0_2_schedule_delete_blocked_by_active_upcoming_appointments(self):
        target_date = timezone.localdate() + datetime.timedelta(days=3)
        schedule = DoctorSchedule.objects.create(
            hospital=self.hospital,
            doctor=self.doctor,
            weekday=target_date.weekday(),
            start_time=datetime.time(9, 0),
            end_time=datetime.time(12, 0),
            slot_minutes=30,
            max_patients=2,
            valid_from=timezone.localdate(),
        )
        appt = Appointment.objects.create(
            hospital=self.hospital,
            doctor=self.doctor,
            patient=self.patient,
            appointment_date=target_date,
            appointment_time=datetime.time(10, 0),
            status=Appointment.Status.CONFIRMED,
        )

        self.client.force_authenticate(user=self.admin_user)
        headers = {"HTTP_X_HOSPITAL_ID": str(self.hospital.id)}
        blocked = self.client.delete(f"/api/clinic/schedules/{schedule.id}/", **headers)
        self.assertEqual(blocked.status_code, status.HTTP_400_BAD_REQUEST, blocked.data)
        self.assertIn("is_available=False", str(blocked.data))
        self.assertTrue(DoctorSchedule.objects.filter(id=schedule.id).exists())

        # Once appointment is cancelled, deleting the schedule succeeds
        appt.status = Appointment.Status.CANCELLED
        appt.cancellation_reason = "Rescheduled"
        appt.save(update_fields=["status", "cancellation_reason"])
        ok = self.client.delete(f"/api/clinic/schedules/{schedule.id}/", **headers)
        self.assertEqual(ok.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(DoctorSchedule.objects.filter(id=schedule.id).exists())

    def test_p0_3_diagnosis_and_prescription_item_protected_from_parent_delete(self):
        from django.db.models import ProtectedError
        from apps.clinic.models import Consultation, Diagnosis, Prescription, PrescriptionItem
        from apps.patients.models import PatientVisit

        visit = PatientVisit.objects.create(
            hospital=self.hospital,
            patient=self.patient,
            visit_number="VIS-P03-CL",
            visit_type=PatientVisit.VisitType.OPD,
            visit_date=timezone.now(),
            status=PatientVisit.Status.IN_PROGRESS,
        )
        cons = Consultation.objects.create(
            hospital=self.hospital,
            patient_visit=visit,
            doctor=self.doctor,
        )
        Diagnosis.objects.create(
            hospital=self.hospital,
            consultation=cons,
            diagnosis_name="Protected Diagnosis",
        )
        with self.assertRaises(ProtectedError):
            cons.delete()

        rx = Prescription.objects.create(hospital=self.hospital, consultation=cons)
        PrescriptionItem.objects.create(
            hospital=self.hospital,
            prescription=rx,
            manual_medicine_name="Test Med",
            dosage="500mg",
            frequency="OD",
            duration_days=3,
            quantity=3,
        )
        with self.assertRaises(ProtectedError):
            rx.delete()
