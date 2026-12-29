import datetime
import hashlib
from django.db import connection, models, transaction
from django.db.models import ProtectedError
from django.utils import timezone
from rest_framework import viewsets, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError, PermissionDenied, NotFound

from apps.clinic.models import (
    DoctorSchedule,
    Appointment,
    Consultation,
    Diagnosis,
    Prescription,
    PrescriptionItem,
)
from apps.clinic.serializers import (
    DoctorScheduleSerializer,
    AppointmentSerializer,
    ConsultationSerializer,
    DiagnosisSerializer,
    PrescriptionSerializer,
    PrescriptionItemSerializer,
)
from apps.clinic.permissions import (
    IsClinicStaff,
    IsClinicalOrPharmacyStaff,
    IsDoctor,
    IsHospitalAdmin,
    IsReceptionist,
    get_hospital_id_from_request,
)
from apps.doctors.models import Doctor
from apps.patients.services import generate_visit_number


def _acquire_appointment_slot_lock(hospital_id, doctor_id, appointment_date, appointment_time) -> None:
    """
    Acquire a PostgreSQL transaction-scoped advisory lock for an appointment slot
    so concurrent bookings on an empty slot cannot double-book.
    """
    if connection.vendor != "postgresql":
        return
    raw_key = f"appt_slot:{hospital_id}:{doctor_id}:{appointment_date.isoformat()}:{appointment_time.isoformat()}"
    digest = hashlib.sha256(raw_key.encode("utf-8")).digest()
    lock_id = int.from_bytes(digest[:8], byteorder="big", signed=True)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [lock_id])
from apps.patients.permissions import get_active_employee_for_hospital, get_employee_model_and_enums
from apps.patients.models import PatientVisit
from apps.patients.serializers import PatientVisitSerializer


class DoctorScheduleViewSet(viewsets.ModelViewSet):
    """
    Doctor Schedule management API:
    - Lists and retrieves doctor schedules scoped to the authorized hospital.
    - Allows Hospital Admin to create/update/delete any schedule for their hospital.
    - Allows Doctor to create/update schedules for their own doctor profile.
    - Prevents unauthorized cross-hospital and cross-doctor tampering.
    """
    serializer_class = DoctorScheduleSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsClinicStaff]

    def get_queryset(self):
        user = self.request.user
        qs = DoctorSchedule.objects.select_related("doctor", "hospital").all()

        if user.is_superuser:
            hospital_id = get_hospital_id_from_request(self.request, self)
            if hospital_id:
                return qs.filter(hospital_id=hospital_id)
            return qs

        hospital_id = get_hospital_id_from_request(self.request, self)
        if not hospital_id:
            # Fallback to employee's hospitals
            Employee, EmployeeRole, ApprovalStatus, EmploymentStatus = get_employee_model_and_enums()
            if not Employee:
                return qs.none()
            user_hospitals = Employee.objects.filter(
                user=user,
                hospital__status="active",
                approval_status=ApprovalStatus.APPROVED,
                employment_status=EmploymentStatus.ACTIVE,
            ).values_list("hospital_id", flat=True)
            return qs.filter(hospital_id__in=user_hospitals)

        employee = get_active_employee_for_hospital(user, hospital_id)
        if not employee:
            return qs.none()

        qs = qs.filter(hospital_id=hospital_id)

        # If user is a Doctor, restrict list/retrieve to their own doctor profile
        if employee.role == "doctor":
            try:
                doctor_profile = Doctor.objects.get(employee=employee, hospital_id=hospital_id)
                return qs.filter(doctor=doctor_profile)
            except Doctor.DoesNotExist:
                return qs.none()

        # Admins, Nurses, Receptionists can view schedules for the hospital
        return qs

    def perform_create(self, serializer):
        user = self.request.user
        target_hospital = serializer.validated_data.get("hospital")
        target_doctor = serializer.validated_data.get("doctor")

        if not target_hospital:
            raise ValidationError({"hospital": "Hospital is required."})

        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, target_hospital.id)
            if not employee:
                raise PermissionDenied("You are not an authorized staff member for this hospital.")

            # Only Admin or the Doctor themselves can create schedules
            if employee.role == "doctor":
                if not hasattr(target_doctor, "employee") or target_doctor.employee_id != employee.id:
                    raise PermissionDenied("Doctors can only create schedules for their own doctor profile.")
            elif employee.role != "hospital_admin" and employee.role != "admin":
                raise PermissionDenied("Only hospital administrators and the doctor themselves can configure schedules.")

        serializer.save()

    def perform_update(self, serializer):
        user = self.request.user
        instance = serializer.instance

        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, instance.hospital_id)
            if not employee:
                raise PermissionDenied("You are not an authorized staff member for this hospital.")

            if employee.role == "doctor":
                if not hasattr(instance.doctor, "employee") or instance.doctor.employee_id != employee.id:
                    raise PermissionDenied("Doctors can only modify schedules for their own doctor profile.")
            elif employee.role != "hospital_admin" and employee.role != "admin":
                raise PermissionDenied("Only hospital administrators and the doctor themselves can modify schedules.")

        serializer.save()

    def perform_destroy(self, instance):
        user = self.request.user

        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, instance.hospital_id)
            if not employee:
                raise PermissionDenied("You are not an authorized staff member for this hospital.")

            if employee.role == "doctor":
                if not hasattr(instance.doctor, "employee") or instance.doctor.employee_id != employee.id:
                    raise PermissionDenied("Doctors can only delete schedules for their own doctor profile.")
            elif employee.role != "hospital_admin" and employee.role != "admin":
                raise PermissionDenied("Only hospital administrators and the doctor themselves can delete schedules.")

        appt_qs = Appointment.objects.filter(
            hospital_id=instance.hospital_id,
            doctor_id=instance.doctor_id,
            status__in=[
                Appointment.Status.PENDING,
                Appointment.Status.CONFIRMED,
                Appointment.Status.CHECKED_IN,
            ],
            appointment_date__gte=instance.valid_from,
            appointment_time__gte=instance.start_time,
            appointment_time__lt=instance.end_time,
        )
        if instance.valid_to:
            appt_qs = appt_qs.filter(appointment_date__lte=instance.valid_to)
        if any(
            appt_date.weekday() == instance.weekday
            for appt_date in appt_qs.values_list("appointment_date", flat=True)
        ):
            raise ValidationError(
                {
                    "detail": (
                        "Cannot delete this schedule because active or upcoming appointments "
                        "depend on it. Mark the schedule unavailable (is_available=False) instead."
                    )
                }
            )

        try:
            instance.delete()
        except ProtectedError:
            raise ValidationError(
                {
                    "detail": (
                        "Cannot delete this doctor schedule because related records exist. "
                        "Mark the schedule unavailable (is_available=False) instead."
                    )
                }
            )


class AppointmentViewSet(viewsets.ModelViewSet):
    """
    Appointment management API:
    - Receptionists and Admins can book and manage appointments.
    - Doctors can view and manage only appointments assigned to them.
    - Concurrency-safe slot reservation via advisory locking and atomic verification.
    """
    serializer_class = AppointmentSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsClinicStaff]
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    def get_queryset(self):
        user = self.request.user
        qs = Appointment.objects.select_related("hospital", "doctor", "patient").all()

        if user.is_superuser:
            hospital_id = get_hospital_id_from_request(self.request, self)
            if hospital_id:
                return qs.filter(hospital_id=hospital_id)
            return qs

        hospital_id = get_hospital_id_from_request(self.request, self)
        if not hospital_id:
            Employee, EmployeeRole, ApprovalStatus, EmploymentStatus = get_employee_model_and_enums()
            if not Employee:
                return qs.none()
            user_hospitals = Employee.objects.filter(
                user=user,
                hospital__status="active",
                approval_status=ApprovalStatus.APPROVED,
                employment_status=EmploymentStatus.ACTIVE,
            ).values_list("hospital_id", flat=True)
            return qs.filter(hospital_id__in=user_hospitals)

        employee = get_active_employee_for_hospital(user, hospital_id)
        if not employee:
            return qs.none()

        qs = qs.filter(hospital_id=hospital_id)

        # Role-based scoping: Doctors see only their own appointments
        if employee.role == "doctor":
            try:
                doctor_profile = Doctor.objects.get(employee=employee, hospital_id=hospital_id)
                return qs.filter(doctor=doctor_profile)
            except Doctor.DoesNotExist:
                return qs.none()

        # Admin, Receptionist, Nurse see all appointments within the hospital
        return qs

    def perform_create(self, serializer):
        user = self.request.user
        target_hospital = serializer.validated_data.get("hospital")
        target_doctor = serializer.validated_data.get("doctor")
        appointment_date = serializer.validated_data.get("appointment_date")
        appointment_time = serializer.validated_data.get("appointment_time")

        if not target_hospital:
            raise ValidationError({"hospital": "Hospital is required."})

        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, target_hospital.id)
            if not employee:
                raise PermissionDenied("You are not an authorized staff member for this hospital.")

            # Booking permission: Receptionist and Admin (Doctors cannot book appointments for others)
            allowed_booking_roles = {"receptionist", "hospital_admin", "admin"}
            if employee.role not in allowed_booking_roles:
                raise PermissionDenied(
                    f"Role '{employee.role}' does not have permission to book appointments. "
                    "Only Receptionists and Hospital Administrators can book appointments."
                )

        # Critical Booking Concurrency Protection
        # Acquire transaction-scoped advisory lock so empty slots cannot double-book
        with transaction.atomic():
            _acquire_appointment_slot_lock(
                target_hospital.id,
                target_doctor.id,
                appointment_date,
                appointment_time,
            )
            active_statuses = [
                Appointment.Status.PENDING,
                Appointment.Status.CONFIRMED,
                Appointment.Status.CHECKED_IN,
            ]
            conflicts = Appointment.objects.select_for_update().filter(
                hospital=target_hospital,
                doctor=target_doctor,
                appointment_date=appointment_date,
                appointment_time=appointment_time,
                status__in=active_statuses,
            )

            # Check if doctor schedule exists for this weekday and is available
            weekday = appointment_date.weekday()
            schedule = DoctorSchedule.objects.filter(
                hospital=target_hospital,
                doctor=target_doctor,
                weekday=weekday,
                is_available=True,
                valid_from__lte=appointment_date,
            ).filter(
                models.Q(valid_to__isnull=True) | models.Q(valid_to__gte=appointment_date)
            ).filter(
                start_time__lte=appointment_time,
                end_time__gt=appointment_time,
            ).first()

            max_allowed = schedule.max_patients if schedule else 1

            if conflicts.count() >= max_allowed:
                raise ValidationError({
                    "appointment_time": "The selected time slot is already fully booked for this doctor."
                })

            serializer.save()

    def perform_update(self, serializer):
        user = self.request.user
        instance = serializer.instance
        target_hospital = instance.hospital

        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, target_hospital.id)
            if not employee:
                raise PermissionDenied("You are not an authorized staff member for this hospital.")

            if employee.role == "doctor":
                # Doctor can only update their own appointments
                if not hasattr(instance.doctor, "employee") or instance.doctor.employee_id != employee.id:
                    raise PermissionDenied("Doctors can only access and update their assigned appointments.")
            elif employee.role not in {"receptionist", "hospital_admin", "admin", "nurse"}:
                raise PermissionDenied(f"Role '{employee.role}' does not have permission to modify appointments.")

        new_date = serializer.validated_data.get("appointment_date", instance.appointment_date)
        new_time = serializer.validated_data.get("appointment_time", instance.appointment_time)
        new_doctor = serializer.validated_data.get("doctor", instance.doctor)

        # If time or date is changing, lock and verify capacity
        if (new_date != instance.appointment_date or
            new_time != instance.appointment_time or
            new_doctor != instance.doctor):

            with transaction.atomic():
                _acquire_appointment_slot_lock(
                    target_hospital.id,
                    new_doctor.id,
                    new_date,
                    new_time,
                )
                active_statuses = [
                    Appointment.Status.PENDING,
                    Appointment.Status.CONFIRMED,
                    Appointment.Status.CHECKED_IN,
                ]
                conflicts = Appointment.objects.select_for_update().filter(
                    hospital=target_hospital,
                    doctor=new_doctor,
                    appointment_date=new_date,
                    appointment_time=new_time,
                    status__in=active_statuses,
                ).exclude(pk=instance.pk)

                weekday = new_date.weekday()
                schedule = DoctorSchedule.objects.filter(
                    hospital=target_hospital,
                    doctor=new_doctor,
                    weekday=weekday,
                    is_available=True,
                    valid_from__lte=new_date,
                ).filter(
                    models.Q(valid_to__isnull=True) | models.Q(valid_to__gte=new_date)
                ).filter(
                    start_time__lte=new_time,
                    end_time__gt=new_time,
                ).first()

                max_allowed = schedule.max_patients if schedule else 1

                if conflicts.count() >= max_allowed:
                    raise ValidationError({
                        "appointment_time": "The rescheduled time slot is already fully booked for this doctor."
                    })

                serializer.save()
        else:
            serializer.save()

    @action(detail=True, methods=["post"], url_path="check-in")
    def check_in(self, request, pk=None):
        """Check‑in an appointment.

        Business rules enforced:
        * Hospital context must be supplied (via X‑Hospital‑ID header or query param).
        * Appointment must belong to the authorized hospital and patient.
        * Only Receptionist, Hospital Admin or privileged staff may perform the action.
        * Appointment status must be CONFIRMED.
        * A PatientVisit is created on first check‑in; subsequent calls are idempotent.
        * Appointment status is transitioned to CHECKED_IN.
        """
        user = request.user
        hospital_id = get_hospital_id_from_request(request, self)
        if not hospital_id:
            raise ValidationError({"hospital": "Hospital context is required for check‑in."})

        # Enforce role – Receptionist or Hospital Admin (or superuser) allowed
        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, hospital_id)
            if not employee:
                raise PermissionDenied("You are not authorized for this hospital.")
            allowed_roles = {"receptionist", "hospital_admin", "admin"}
            if employee.role not in allowed_roles:
                raise PermissionDenied(f"Role '{employee.role}' cannot perform check‑in.")

        # Lock the appointment row to prevent race conditions
        try:
            with transaction.atomic():
                appointment = Appointment.objects.select_for_update().get(pk=pk, hospital_id=hospital_id)
                # If already checked in, return existing data (idempotent)
                if appointment.patient_visit:
                    visit = appointment.patient_visit
                    appt_serializer = AppointmentSerializer(appointment, context={"request": request})
                    visit_serializer = PatientVisitSerializer(visit, context={"request": request})
                    return Response({
                        "appointment": appt_serializer.data,
                        "patient_visit": visit_serializer.data,
                        "detail": "Already checked in.",
                    })
                # Validate status - only CONFIRMED appointments can be checked in
                if appointment.status != Appointment.Status.CONFIRMED:
                    raise ValidationError({"status": "Only confirmed appointments can be checked in."})
                # Create PatientVisit with concurrency-safe hospital/date visit_number
                visit_number = generate_visit_number(appointment.hospital_id)
                visit = PatientVisit.objects.create(
                    hospital=appointment.hospital,
                    patient=appointment.patient,
                    visit_number=visit_number,
                    visit_type=PatientVisit.VisitType.OPD,
                    visit_date=timezone.now(),
                    status=PatientVisit.Status.REGISTERED,
                )
                # Link and update status
                appointment.patient_visit = visit
                appointment.status = Appointment.Status.CHECKED_IN
                appointment.save()

                from apps.workflow.integrations import on_visit_checked_in

                on_visit_checked_in(appointment, visit)
        except Appointment.DoesNotExist:
            raise NotFound("Appointment not found for this hospital.")

        # Serialize response
        appt_serializer = AppointmentSerializer(appointment, context={"request": request})
        visit_serializer = PatientVisitSerializer(visit, context={"request": request})
        return Response({
            "appointment": appt_serializer.data,
            "patient_visit": visit_serializer.data,
        }, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="cancel")
    def cancel(self, request, pk=None):
        """
        POST /api/clinic/appointments/{id}/cancel/
        Cancels an appointment atomically with mandatory cancellation_reason.
        For CHECKED_IN appointments linked to a PatientVisit, verifies no
        Consultation has started and delegates coordinated cancellation to
        WorkflowOrchestrator.cancel_visit().
        """
        from django.core.exceptions import ValidationError as DjangoValidationError
        from apps.workflow.models import WorkflowInstance
        from apps.workflow.services import WorkflowOrchestrator

        user = request.user
        hospital_id = get_hospital_id_from_request(request, self)
        if not hospital_id:
            raise ValidationError({"hospital": "Hospital context is required for appointment cancellation."})

        raw_reason = request.data.get("cancellation_reason")
        if not isinstance(raw_reason, str) or not raw_reason.strip():
            raise ValidationError({
                "cancellation_reason": "Cancellation reason must be a non-empty string."
            })
        cancellation_reason = raw_reason.strip()

        employee = None
        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, hospital_id)
            if not employee:
                raise PermissionDenied("You are not authorized for this hospital.")
            if employee.role not in {"receptionist", "hospital_admin", "admin", "doctor"}:
                raise PermissionDenied(f"Role '{employee.role}' cannot cancel appointments.")

        try:
            with transaction.atomic():
                visit_id = (
                    Appointment.objects.filter(pk=pk, hospital_id=hospital_id)
                    .values_list("patient_visit_id", flat=True)
                    .first()
                )
                if visit_id:
                    WorkflowInstance.objects.select_for_update().filter(
                        patient_visit_id=visit_id
                    ).first()
                    PatientVisit.objects.select_for_update().get(pk=visit_id)

                appointment = (
                    Appointment.objects.select_for_update(of=("self",))
                    .select_related("doctor__employee")
                    .get(pk=pk, hospital_id=hospital_id)
                )

                if visit_id is None and appointment.patient_visit_id is not None:
                    raise ValidationError({
                        "status": "Appointment was concurrently checked in; retry cancellation."
                    })

                if not user.is_superuser and employee.role == "doctor":
                    if not hasattr(appointment.doctor, "employee") or appointment.doctor.employee_id != employee.id:
                        raise PermissionDenied("Doctors can only cancel their own assigned appointments.")

                if appointment.status in (
                    Appointment.Status.COMPLETED,
                    Appointment.Status.NO_SHOW,
                    Appointment.Status.CANCELLED,
                ):
                    raise ValidationError({
                        "status": f"Cannot cancel an appointment with status '{appointment.status}'."
                    })

                if appointment.status == Appointment.Status.CHECKED_IN and appointment.patient_visit_id:
                    if Consultation.objects.filter(
                        hospital_id=appointment.hospital_id,
                        patient_visit_id=appointment.patient_visit_id,
                    ).exists():
                        raise ValidationError({
                            "status": "Cannot cancel a checked-in appointment after consultation has started."
                        })
                    appointment.cancellation_reason = cancellation_reason
                    appointment.save(update_fields=["cancellation_reason", "updated_at"])
                    try:
                        WorkflowOrchestrator.cancel_visit(
                            appointment.patient_visit_id,
                            actor_user=user,
                            actor_employee=employee,
                            reason=cancellation_reason,
                        )
                    except DjangoValidationError as exc:
                        detail = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
                        raise ValidationError(detail)
                    appointment.refresh_from_db()
                else:
                    appointment.status = Appointment.Status.CANCELLED
                    appointment.cancellation_reason = cancellation_reason
                    appointment.save(update_fields=["status", "cancellation_reason", "updated_at"])
        except Appointment.DoesNotExist:
            raise NotFound("Appointment not found for this hospital.")

        return Response(
            AppointmentSerializer(appointment, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )


class DoctorAvailabilityView(viewsets.ViewSet):
    """
    GET /api/clinic/doctors/{id}/available-slots/?date=YYYY-MM-DD
    Generates available time slots for a doctor on a specific date:
    - Scoped to active DoctorSchedule.
    - Excludes booked/confirmed appointments.
    - Validates hospital context.
    """
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsClinicStaff]

    def list_slots(self, request, doctor_id=None):
        hospital_id = get_hospital_id_from_request(request, self)
        if not hospital_id:
            raise ValidationError({"hospital": "Hospital context (X-Hospital-ID header or hospital parameter) is required."})

        date_str = request.query_params.get("date")
        if not date_str:
            raise ValidationError({"date": "Query parameter 'date' (YYYY-MM-DD) is required."})

        try:
            target_date = datetime.date.fromisoformat(date_str)
        except ValueError:
            raise ValidationError({"date": "Invalid date format. Use YYYY-MM-DD."})

        try:
            doctor = Doctor.objects.get(id=doctor_id, hospital_id=hospital_id)
        except (Doctor.DoesNotExist, ValueError):
            raise NotFound(detail="Doctor not found in this hospital.")

        if doctor.status != Doctor.Status.ACTIVE:
            return Response({
                "doctor_id": str(doctor.id),
                "doctor_name": doctor.full_name,
                "date": str(target_date),
                "status": doctor.status,
                "available_slots": [],
            })

        weekday = target_date.weekday()

        # Fetch active schedules for this weekday
        schedules = DoctorSchedule.objects.filter(
            hospital_id=hospital_id,
            doctor=doctor,
            weekday=weekday,
            is_available=True,
            valid_from__lte=target_date,
        ).filter(
            models.Q(valid_to__isnull=True) | models.Q(valid_to__gte=target_date)
        ).order_by("start_time")

        # Fetch existing active bookings for this doctor and date
        active_statuses = [
            Appointment.Status.PENDING,
            Appointment.Status.CONFIRMED,
            Appointment.Status.CHECKED_IN,
        ]
        existing_bookings = Appointment.objects.filter(
            hospital_id=hospital_id,
            doctor=doctor,
            appointment_date=target_date,
            status__in=active_statuses,
        ).values_list("appointment_time", flat=True)

        # Count bookings per time
        from collections import Counter
        booking_counts = Counter(existing_bookings)

        available_slots = []

        for schedule in schedules:
            slot_delta = datetime.timedelta(minutes=schedule.slot_minutes)
            current_dt = datetime.datetime.combine(target_date, schedule.start_time)
            end_dt = datetime.datetime.combine(target_date, schedule.end_time)

            while current_dt + slot_delta <= end_dt:
                slot_time = current_dt.time()
                booked_count = booking_counts.get(slot_time, 0)
                available_capacity = schedule.max_patients - booked_count

                if available_capacity > 0:
                    available_slots.append({
                        "time": slot_time.strftime("%H:%M:%S"),
                        "display_time": slot_time.strftime("%I:%M %p"),
                        "slot_minutes": schedule.slot_minutes,
                        "available_capacity": available_capacity,
                    })

                current_dt += slot_delta

        return Response({
            "doctor_id": str(doctor.id),
            "doctor_name": doctor.full_name,
            "date": str(target_date),
            "weekday": DoctorSchedule.Weekday(weekday).label,
            "total_available_slots": len(available_slots),
            "available_slots": available_slots,
        })


class ConsultationViewSet(viewsets.ModelViewSet):
    """
    Consultation Management API:
    - Lists and retrieves consultations scoped to the authorized hospital.
    - Receptionists are strictly forbidden from accessing clinical notes.
    - Doctors can only create consultations for their assigned patient visits and view/manage their own consultations.
    - Hospital Admins and Nurses have view-only access across the hospital.
    - Supports custom action 'complete' to finalize clinical documentation.
    - Delete: Disabled (HTTP 405) to preserve clinical consultation history.
    """
    serializer_class = ConsultationSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsClinicStaff]
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    def get_queryset(self):
        user = self.request.user
        qs = Consultation.objects.select_related(
            "hospital",
            "doctor",
            "patient_visit",
            "patient_visit__patient",
            "appointment",
        ).prefetch_related(
            "diagnoses",
            "prescriptions",
            "prescriptions__items",
        ).all()

        hospital_id = get_hospital_id_from_request(self.request, self)
        if not hospital_id and not user.is_superuser:
            return qs.none()

        if user.is_superuser:
            if hospital_id:
                return qs.filter(hospital_id=hospital_id)
            return qs

        employee = get_active_employee_for_hospital(user, hospital_id)
        if not employee:
            return qs.none()

        # Receptionist is strictly forbidden from viewing consultations / clinical notes
        if employee.role == "receptionist":
            raise PermissionDenied("Reception staff cannot access medical consultations.")

        qs = qs.filter(hospital_id=hospital_id)

        # Doctors see only their own consultations
        if employee.role == "doctor":
            try:
                doctor_profile = Doctor.objects.get(employee=employee, hospital_id=hospital_id)
                return qs.filter(doctor=doctor_profile)
            except Doctor.DoesNotExist:
                return qs.none()

        # Admin and Nurse can view consultations for clinical oversight
        return qs

    def perform_create(self, serializer):
        user = self.request.user
        target_hospital = serializer.validated_data.get("hospital")
        target_doctor = serializer.validated_data.get("doctor")
        patient_visit = serializer.validated_data.get("patient_visit")
        appointment = serializer.validated_data.get("appointment")

        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, target_hospital.id)
            if not employee:
                raise PermissionDenied("You are not an authorized staff member for this hospital.")

            # Only Doctors can conduct/create consultations
            if employee.role != "doctor":
                raise PermissionDenied(f"Role '{employee.role}' cannot create clinical consultations. Only doctors can.")

            # Doctor can only create consultations for their own doctor profile
            if not hasattr(target_doctor, "employee") or target_doctor.employee_id != employee.id:
                raise PermissionDenied("Doctors can only create consultations for their own doctor profile.")

        # BIZ-AUD-01: Concurrency Protection on Consultation Creation
        # Global lock order: WorkflowInstance -> PatientVisit -> Consultation
        with transaction.atomic():
            if patient_visit:
                from apps.workflow.models import WorkflowInstance

                WorkflowInstance.objects.select_for_update().filter(patient_visit_id=patient_visit.pk).first()
                locked_visit = PatientVisit.objects.select_for_update().get(pk=patient_visit.pk)
                if locked_visit.hospital_id != target_hospital.id:
                    raise ValidationError({"patient_visit": "Patient visit does not belong to the selected hospital."})

                if Consultation.objects.filter(hospital=target_hospital, patient_visit=locked_visit).exists():
                    raise ValidationError({"patient_visit": "A consultation already exists for this patient visit."})

                # Update patient visit status to IN_PROGRESS if currently REGISTERED
                if locked_visit.status == PatientVisit.Status.REGISTERED:
                    locked_visit.status = PatientVisit.Status.IN_PROGRESS
                    locked_visit.save(update_fields=["status", "updated_at"])

            # If appointment is linked, verify doctor assignment
            if appointment and not user.is_superuser:
                if appointment.doctor_id != target_doctor.id:
                    raise PermissionDenied("Cannot create consultation for an appointment assigned to another doctor.")

            consultation = serializer.save()
            from apps.workflow.integrations import on_consultation_started

            actor_emp = None if user.is_superuser else get_active_employee_for_hospital(user, target_hospital.id)
            on_consultation_started(consultation, actor_user=user, actor_employee=actor_emp)

    def perform_update(self, serializer):
        user = self.request.user
        instance = serializer.instance
        hospital_id = instance.hospital_id

        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, hospital_id)
            if not employee:
                raise PermissionDenied("You are not authorized for this hospital.")

            if employee.role != "doctor":
                raise PermissionDenied("Only doctors can update clinical consultations.")

            # Doctor ownership enforcement
            if not hasattr(instance.doctor, "employee") or instance.doctor.employee_id != employee.id:
                raise PermissionDenied("Doctors can only modify their own consultations.")

        serializer.save()

    @action(detail=True, methods=["post"], url_path="complete")
    def complete(self, request, pk=None):
        """
        Marks consultation as completed:
        - Locks consultation and linked appointment/visit in an atomic transaction.
        - Transitions Appointment to COMPLETED.
        - Transitions PatientVisit to COMPLETED.
        """
        user = request.user
        hospital_id = get_hospital_id_from_request(request, self)
        if not hospital_id:
            raise ValidationError({"hospital": "Hospital context is required."})

        consultation = self.get_object()

        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, hospital_id)
            if not employee:
                raise PermissionDenied("You are not authorized for this hospital.")

            if employee.role != "doctor":
                raise PermissionDenied("Only doctors can complete consultations.")

            if not hasattr(consultation.doctor, "employee") or consultation.doctor.employee_id != employee.id:
                raise PermissionDenied("Doctors can only complete their own consultations.")

        with transaction.atomic():
            # Consistent global locking order: WorkflowInstance -> PatientVisit -> Consultation -> Appointment
            from apps.workflow.models import WorkflowInstance
            from apps.workflow.integrations import on_consultation_completed

            if consultation.patient_visit_id:
                WorkflowInstance.objects.select_for_update().filter(
                    patient_visit_id=consultation.patient_visit_id
                ).first()
                locked_visit = PatientVisit.objects.select_for_update().get(pk=consultation.patient_visit_id)
                if locked_visit.status == PatientVisit.Status.CANCELLED:
                    raise ValidationError({
                        "patient_visit": "Cannot complete a consultation for a cancelled patient visit."
                    })

            locked_consultation = Consultation.objects.select_for_update().get(pk=consultation.pk)

            locked_consultation.status = Consultation.Status.COMPLETED
            if not locked_consultation.completed_at:
                locked_consultation.completed_at = timezone.now()
            locked_consultation.save(update_fields=["status", "completed_at", "updated_at"])

            # Update linked Appointment (preserves Appointment lifecycle)
            if locked_consultation.appointment_id:
                appt = Appointment.objects.select_for_update().get(pk=locked_consultation.appointment_id)
                if appt.status not in [Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW]:
                    appt.status = Appointment.Status.COMPLETED
                    appt.save(update_fields=["status", "updated_at"])

            actor_emp = None if user.is_superuser else get_active_employee_for_hospital(user, hospital_id)
            on_consultation_completed(
                locked_consultation,
                actor_user=user,
                actor_employee=actor_emp,
            )

        serializer = self.get_serializer(locked_consultation)
        return Response({
            "consultation": serializer.data,
            "detail": "Consultation completed successfully.",
        }, status=status.HTTP_200_OK)


class DiagnosisViewSet(viewsets.ModelViewSet):
    """
    Diagnosis Management API:
    - Lists, retrieves, creates, updates, and deletes diagnoses.
    - Tenant-scoped to the active hospital.
    - Only doctors can manage diagnoses for their consultations.
    - Non-clinical staff (receptionists) are forbidden.
    - Diagnoses on completed consultations cannot be modified.
    """
    serializer_class = DiagnosisSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsClinicStaff]

    def get_queryset(self):
        user = self.request.user
        qs = Diagnosis.objects.select_related("hospital", "consultation", "consultation__doctor").all()

        hospital_id = get_hospital_id_from_request(self.request, self)
        if not hospital_id and not user.is_superuser:
            return qs.none()

        if user.is_superuser:
            if hospital_id:
                return qs.filter(hospital_id=hospital_id)
            return qs

        employee = get_active_employee_for_hospital(user, hospital_id)
        if not employee:
            return qs.none()

        if employee.role == "receptionist":
            raise PermissionDenied("Reception staff cannot access diagnosis data.")

        qs = qs.filter(hospital_id=hospital_id)

        # Doctors see diagnoses for their own consultations
        if employee.role == "doctor":
            try:
                doctor_profile = Doctor.objects.get(employee=employee, hospital_id=hospital_id)
                return qs.filter(consultation__doctor=doctor_profile)
            except Doctor.DoesNotExist:
                return qs.none()

        # Admin and Nurse can view
        return qs

    def perform_create(self, serializer):
        user = self.request.user
        target_hospital = serializer.validated_data.get("hospital")
        consultation = serializer.validated_data.get("consultation")

        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, target_hospital.id)
            if not employee:
                raise PermissionDenied("You are not an authorized staff member for this hospital.")

            if employee.role != "doctor":
                raise PermissionDenied("Only doctors can record diagnoses.")

            # Doctor can only add diagnosis to their own consultation
            if not hasattr(consultation.doctor, "employee") or consultation.doctor.employee_id != employee.id:
                raise PermissionDenied("Doctors can only record diagnoses for their own consultations.")

        serializer.save()

    def perform_update(self, serializer):
        user = self.request.user
        instance = serializer.instance
        consultation = instance.consultation

        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, instance.hospital_id)
            if not employee:
                raise PermissionDenied("You are not authorized for this hospital.")

            if employee.role != "doctor":
                raise PermissionDenied("Only doctors can modify diagnoses.")

            if not hasattr(consultation.doctor, "employee") or consultation.doctor.employee_id != employee.id:
                raise PermissionDenied("Doctors can only modify diagnoses on their own consultations.")

        serializer.save()

    def perform_destroy(self, instance):
        user = self.request.user
        consultation = instance.consultation

        # SEC-AUD-02: Block diagnosis deletion on completed consultation
        if consultation.is_completed:
            raise PermissionDenied("Cannot delete diagnosis from a completed consultation.")

        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, instance.hospital_id)
            if not employee:
                raise PermissionDenied("You are not authorized for this hospital.")

            if employee.role != "doctor":
                raise PermissionDenied("Only doctors can delete diagnoses.")

            if not hasattr(consultation.doctor, "employee") or consultation.doctor.employee_id != employee.id:
                raise PermissionDenied("Doctors can only delete diagnoses from their own consultations.")

        instance.delete()


class PrescriptionViewSet(viewsets.ModelViewSet):
    """
    Prescription Management API:
    - Lists, retrieves, creates, and updates prescriptions.
    - Tenant-scoped to the active hospital.
    - Doctors can only create/manage prescriptions for their own consultations.
    - Receptionists are strictly forbidden.
    - Nurses, Admins, and Pharmacists have read-only access within their hospital.
    - Completed consultations cannot have prescriptions added or modified.
    - Delete: Disabled (HTTP 405) to preserve clinical prescription history.
    """
    serializer_class = PrescriptionSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsClinicalOrPharmacyStaff]
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    def get_queryset(self):
        user = self.request.user
        qs = Prescription.objects.select_related(
            "hospital",
            "consultation",
            "consultation__doctor",
            "consultation__patient_visit",
            "consultation__patient_visit__patient",
        ).prefetch_related("items").all()

        hospital_id = get_hospital_id_from_request(self.request, self)
        if not hospital_id and not user.is_superuser:
            return qs.none()

        if user.is_superuser:
            if hospital_id:
                qs = qs.filter(hospital_id=hospital_id)
        else:
            employee = get_active_employee_for_hospital(user, hospital_id)
            if not employee:
                return qs.none()

            # Receptionists strictly forbidden from prescriptions
            if employee.role == "receptionist":
                raise PermissionDenied("Reception staff cannot access prescriptions.")

            qs = qs.filter(hospital_id=hospital_id)

            # Doctors see only prescriptions for their own consultations
            if employee.role == "doctor":
                try:
                    doctor_profile = Doctor.objects.get(employee=employee, hospital_id=hospital_id)
                    qs = qs.filter(consultation__doctor=doctor_profile)
                except Doctor.DoesNotExist:
                    return qs.none()

        # Query param filters
        consultation_id = self.request.query_params.get("consultation") or self.request.query_params.get("consultation_id")
        if consultation_id:
            qs = qs.filter(consultation_id=consultation_id)

        patient_id = self.request.query_params.get("patient") or self.request.query_params.get("patient_id")
        if patient_id:
            qs = qs.filter(consultation__patient_visit__patient_id=patient_id)

        return qs

    def perform_create(self, serializer):
        user = self.request.user
        target_hospital = serializer.validated_data.get("hospital")
        consultation = serializer.validated_data.get("consultation")

        if not target_hospital:
            raise ValidationError({"hospital": "Hospital is required."})
        if not consultation:
            raise ValidationError({"consultation": "Consultation is required."})

        # Completed consultation check
        if consultation.is_completed:
            raise ValidationError({"consultation": "Cannot create prescriptions on a completed consultation."})

        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, target_hospital.id)
            if not employee:
                raise PermissionDenied("You are not an authorized staff member for this hospital.")

            if employee.role != "doctor":
                raise PermissionDenied("Only doctors can create prescriptions.")

            # Doctor can only create prescriptions for their own consultations
            if not hasattr(consultation.doctor, "employee") or consultation.doctor.employee_id != employee.id:
                raise PermissionDenied("Doctors can only prescribe for their own consultations.")

        serializer.save()

    def perform_update(self, serializer):
        user = self.request.user
        instance = serializer.instance
        consultation = instance.consultation

        # Completed consultation check
        if consultation.is_completed:
            raise ValidationError({"non_field_errors": ["Cannot modify prescriptions on a completed consultation."]})

        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, instance.hospital_id)
            if not employee:
                raise PermissionDenied("You are not authorized for this hospital.")

            if employee.role != "doctor":
                raise PermissionDenied("Only doctors can modify prescriptions.")

            if not hasattr(consultation.doctor, "employee") or consultation.doctor.employee_id != employee.id:
                raise PermissionDenied("Doctors can only modify their own prescriptions.")

        serializer.save()


class PrescriptionItemViewSet(viewsets.ModelViewSet):
    """
    Prescription Item Management API:
    - Lists, retrieves, creates, updates, and deletes individual prescription line items.
    - Scoped to the active hospital.
    - Only prescribing doctors can add, modify, or remove items.
    - Completed consultation locks all items against modification or deletion.
    - Receptionists forbidden.
    - Nurses, Admins, and Pharmacists have read access.
    """
    serializer_class = PrescriptionItemSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsClinicalOrPharmacyStaff]

    def get_queryset(self):
        user = self.request.user
        qs = PrescriptionItem.objects.select_related(
            "hospital",
            "prescription",
            "prescription__consultation",
            "prescription__consultation__doctor",
        ).all()

        hospital_id = get_hospital_id_from_request(self.request, self)
        if not hospital_id and not user.is_superuser:
            return qs.none()

        if user.is_superuser:
            if hospital_id:
                qs = qs.filter(hospital_id=hospital_id)
        else:
            employee = get_active_employee_for_hospital(user, hospital_id)
            if not employee:
                return qs.none()

            if employee.role == "receptionist":
                raise PermissionDenied("Reception staff cannot access prescription items.")

            qs = qs.filter(hospital_id=hospital_id)

            if employee.role == "doctor":
                try:
                    doctor_profile = Doctor.objects.get(employee=employee, hospital_id=hospital_id)
                    qs = qs.filter(prescription__consultation__doctor=doctor_profile)
                except Doctor.DoesNotExist:
                    return qs.none()

        # Query param filters
        prescription_id = self.request.query_params.get("prescription") or self.request.query_params.get("prescription_id")
        if prescription_id:
            qs = qs.filter(prescription_id=prescription_id)

        return qs

    def perform_create(self, serializer):
        user = self.request.user
        target_hospital = serializer.validated_data.get("hospital")
        prescription = serializer.validated_data.get("prescription")

        if not target_hospital:
            raise ValidationError({"hospital": "Hospital is required."})
        if not prescription:
            raise ValidationError({"prescription": "Prescription is required."})

        # Completed consultation check
        if prescription.is_completed:
            raise ValidationError({"prescription": "Cannot add items to a prescription on a completed consultation."})

        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, target_hospital.id)
            if not employee:
                raise PermissionDenied("You are not an authorized staff member for this hospital.")

            if employee.role != "doctor":
                raise PermissionDenied("Only doctors can add prescription items.")

            # Doctor can only add items to their own prescriptions
            consultation = prescription.consultation
            if not hasattr(consultation.doctor, "employee") or consultation.doctor.employee_id != employee.id:
                raise PermissionDenied("Doctors can only add items to their own prescriptions.")

        serializer.save()

    def perform_update(self, serializer):
        user = self.request.user
        instance = serializer.instance
        prescription = instance.prescription

        # Completed consultation check
        if prescription.is_completed:
            raise ValidationError({"non_field_errors": ["Cannot modify prescription items on a completed consultation."]})

        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, instance.hospital_id)
            if not employee:
                raise PermissionDenied("You are not authorized for this hospital.")

            if employee.role != "doctor":
                raise PermissionDenied("Only doctors can modify prescription items.")

            consultation = prescription.consultation
            if not hasattr(consultation.doctor, "employee") or consultation.doctor.employee_id != employee.id:
                raise PermissionDenied("Doctors can only modify items on their own prescriptions.")

        serializer.save()

    def perform_destroy(self, instance):
        user = self.request.user
        prescription = instance.prescription

        # Completed consultation check
        if prescription.is_completed:
            raise PermissionDenied("Cannot delete prescription items from a completed consultation.")

        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, instance.hospital_id)
            if not employee:
                raise PermissionDenied("You are not authorized for this hospital.")

            if employee.role != "doctor":
                raise PermissionDenied("Only doctors can delete prescription items.")

            consultation = prescription.consultation
            if not hasattr(consultation.doctor, "employee") or consultation.doctor.employee_id != employee.id:
                raise PermissionDenied("Doctors can only delete items from their own prescriptions.")

        try:
            instance.delete()
        except ProtectedError:
            raise ValidationError(
                {"detail": "Cannot delete this prescription item because dispensing records exist."}
            )


class DoctorQueueView(viewsets.ViewSet):
    """
    GET /api/clinic/doctor-queue/
    WorkflowTask-backed consultation queue for Doctors, Nurses, and Hospital Admins:
    - Hospital-scoped via X-Hospital-ID / hospital query param.
    - Doctors see only their own assigned consultation tasks.
    - Nurses, Hospital Admins, and Superusers see all tasks including unassigned walk-ins.
    - Receptionists are denied.
    """
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsClinicStaff]

    def list(self, request):
        from apps.core.models import DepartmentType
        from apps.workflow.models import WorkflowTask

        user = request.user
        hospital_id = get_hospital_id_from_request(request, self)
        if not hospital_id:
            raise ValidationError({"hospital": "Hospital context is required."})

        qs = (
            WorkflowTask.objects.select_related(
                "workflow",
                "patient_visit",
                "patient_visit__patient",
                "patient_visit__appointment",
                "patient_visit__appointment__doctor",
                "assigned_employee",
            )
            .filter(
                hospital_id=hospital_id,
                department_type=DepartmentType.CLINICAL,
                task_type=WorkflowTask.TaskType.CONSULTATION,
            )
            .order_by("created_at")
        )

        is_doctor = False
        doctor_profile = None
        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, hospital_id)
            if not employee:
                raise PermissionDenied("You are not authorized for this hospital.")
            if employee.role == "receptionist":
                raise PermissionDenied("Reception staff cannot access the clinical consultation queue.")
            if employee.role == "doctor":
                is_doctor = True
                doctor_profile = Doctor.objects.filter(
                    employee=employee,
                    hospital_id=hospital_id,
                ).first()
                if doctor_profile is None:
                    return Response([], status=status.HTTP_200_OK)
                qs = qs.filter(assigned_employee=employee)

        status_filter = request.query_params.get("status")
        if status_filter == "waiting":
            qs = qs.filter(status__in=[WorkflowTask.Status.PENDING, WorkflowTask.Status.READY])
        elif status_filter:
            qs = qs.filter(status=status_filter)

        unassigned = request.query_params.get("unassigned")
        if unassigned and unassigned.lower() in ("true", "1"):
            qs = qs.filter(assigned_employee__isnull=True)

        tasks = list(qs)
        visit_ids = [t.patient_visit_id for t in tasks]
        all_consultations_qs = Consultation.objects.select_related("doctor").filter(
            hospital_id=hospital_id,
            patient_visit_id__in=visit_ids,
        )
        other_doctor_visit_ids = set()
        if is_doctor:
            other_doctor_visit_ids = set(
                all_consultations_qs.exclude(doctor=doctor_profile).values_list(
                    "patient_visit_id", flat=True
                )
            )
            consultations_qs = list(all_consultations_qs.filter(doctor=doctor_profile))
        else:
            consultations_qs = list(all_consultations_qs)

        consultations_by_id = {c.id: c for c in consultations_qs}
        consultations_by_visit = {c.patient_visit_id: c for c in consultations_qs}

        results = []
        for task in tasks:
            visit = task.patient_visit
            patient = visit.patient
            appt = getattr(visit, "appointment", None)
            if task.reference_model == "clinic.Consultation" and task.reference_id:
                consultation = consultations_by_id.get(task.reference_id)
                if is_doctor and consultation is None:
                    continue
            else:
                consultation = consultations_by_visit.get(visit.id)
                if is_doctor and consultation is None and visit.id in other_doctor_visit_ids:
                    continue

            assigned_doctor_id = None
            if consultation and consultation.doctor_id:
                assigned_doctor_id = str(consultation.doctor_id)
            elif appt and appt.doctor_id:
                assigned_doctor_id = str(appt.doctor_id)

            results.append({
                "task_id": str(task.id),
                "workflow_id": str(task.workflow_id),
                "workflow_task_status": task.status,
                "is_required": task.is_required,
                "assigned_employee_id": str(task.assigned_employee_id) if task.assigned_employee_id else None,
                "assigned_doctor_id": assigned_doctor_id,
                "patient_id": str(patient.id),
                "patient_number": patient.patient_number,
                "patient_name": patient.full_name,
                "patient_gender": patient.gender,
                "patient_date_of_birth": patient.date_of_birth.isoformat() if patient.date_of_birth else None,
                "patient_visit_id": str(visit.id),
                "visit_number": visit.visit_number,
                "visit_type": visit.visit_type,
                "visit_status": visit.status,
                "check_in_time": visit.visit_date.isoformat() if visit.visit_date else None,
                "appointment_id": str(appt.id) if appt else None,
                "appointment_date": appt.appointment_date.isoformat() if appt else None,
                "appointment_time": appt.appointment_time.isoformat() if appt else None,
                "consultation_id": str(consultation.id) if consultation else None,
                "consultation_status": consultation.status if consultation else None,
            })

        return Response(results, status=status.HTTP_200_OK)
