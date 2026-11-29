from django.urls import path, include
from rest_framework.routers import DefaultRouter

from apps.clinic.views import (
    DoctorScheduleViewSet,
    AppointmentViewSet,
    DoctorAvailabilityView,
    ConsultationViewSet,
    DiagnosisViewSet,
    PrescriptionViewSet,
    DoctorAppointmentWorkspaceView,
)

router = DefaultRouter()
router.register(r"clinic/schedules", DoctorScheduleViewSet, basename="clinic-schedule")
router.register(r"clinic/appointments", AppointmentViewSet, basename="clinic-appointment")
router.register(r"clinic/consultations", ConsultationViewSet, basename="clinic-consultation")
router.register(r"clinic/diagnoses", DiagnosisViewSet, basename="clinic-diagnosis")
router.register(r"clinic/prescriptions", PrescriptionViewSet, basename="clinic-prescription")

urlpatterns = [
    path(
        "clinic/doctors/<uuid:doctor_id>/available-slots/",
        DoctorAvailabilityView.as_view({"get": "list_slots"}),
        name="clinic-doctor-available-slots",
    ),
    path(
        "clinic/appointments/<uuid:appointment_id>/workspace/",
        DoctorAppointmentWorkspaceView.as_view(),
        name="clinic-appointment-workspace",
    ),
    path("", include(router.urls)),
]