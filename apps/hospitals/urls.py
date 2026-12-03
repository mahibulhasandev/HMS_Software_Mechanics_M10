from django.urls import path, include
from rest_framework.routers import DefaultRouter

from apps.hospitals.views import (
    PlatformHospitalViewSet,
    HospitalProfileView,
)

platform_router = DefaultRouter()
platform_router.register(r"hospitals", PlatformHospitalViewSet, basename="platform-hospital")

urlpatterns = [
    # Platform Super Admin endpoints: /api/platform/hospitals/
    path("platform/", include(platform_router.urls)),

    # Hospital Admin endpoints: /api/admin/hospital-profile/
    path("admin/hospital-profile/", HospitalProfileView.as_view(), name="admin-hospital-profile"),
]
