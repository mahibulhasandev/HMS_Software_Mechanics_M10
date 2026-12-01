from django.urls import path, include
from rest_framework.routers import DefaultRouter

from apps.clinic.views import (
    DoctorScheduleViewSet,
    AppointmentViewSet,
    DoctorAvailabilityView,
    DoctorQueueView,
    ConsultationViewSet,
    DiagnosisViewSet,
    PrescriptionViewSet,
    PrescriptionItemViewSet,
)

router = DefaultRouter()
router.register(r"clinic/schedules", DoctorScheduleViewSet, basename="clinic-schedule")
router.register(r"clinic/appointments", AppointmentViewSet, basename="clinic-appointment")
router.register(r"clinic/consultations", ConsultationViewSet, basename="clinic-consultation")
router.register(r"clinic/diagnoses", DiagnosisViewSet, basename="clinic-diagnosis")
router.register(r"clinic/prescriptions", PrescriptionViewSet, basename="clinic-prescription")
router.register(r"clinic/prescription-items", PrescriptionItemViewSet, basename="clinic-prescription-item")

urlpatterns = [
    path(
        "clinic/doctors/<uuid:doctor_id>/available-slots/",
        DoctorAvailabilityView.as_view({"get": "list_slots"}),
        name="clinic-doctor-available-slots",
    ),
    path(
        "clinic/doctor-queue/",
        DoctorQueueView.as_view({"get": "list"}),
        name="clinic-doctor-queue",
    ),
    path("", include(router.urls)),
]
