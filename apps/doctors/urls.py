from django.urls import path, include
from rest_framework.routers import DefaultRouter

from apps.doctors.views import (
    DoctorDepartmentViewSet,
    DoctorSpecializationViewSet,
    DoctorViewSet,
)

router = DefaultRouter()
router.register(r"doctors/departments", DoctorDepartmentViewSet, basename="doctor-department")
router.register(r"doctors/specializations", DoctorSpecializationViewSet, basename="doctor-specialization")
router.register(r"doctors", DoctorViewSet, basename="doctor")

urlpatterns = [
    path("", include(router.urls)),
]