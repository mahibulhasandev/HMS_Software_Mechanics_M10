
from rest_framework.routers import DefaultRouter

from .views import (
    MedicineCategoryViewSet,
    MedicineViewSet,
)

router = DefaultRouter()

router.register(
    r"medicine-categories",
    MedicineCategoryViewSet,
    basename="medicine-category",
)

router.register(
    r"medicines",
    MedicineViewSet,
    basename="medicine",
)

urlpatterns = router.urls
