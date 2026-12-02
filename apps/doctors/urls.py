from rest_framework.routers import DefaultRouter

from apps.doctors.views import DoctorDepartmentViewSet, DoctorViewSet

router = DefaultRouter()

router.register(
    r"doctors",
    DoctorViewSet,
    basename="doctor",
)
router.register(
    r"doctor-departments",
    DoctorDepartmentViewSet,
    basename="doctor-department",
)

urlpatterns = router.urls
