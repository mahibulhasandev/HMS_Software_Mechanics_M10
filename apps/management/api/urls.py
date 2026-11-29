
from rest_framework.routers import DefaultRouter

from apps.management.api.views import (
    AssetCategoryViewSet,
    AssetViewSet,
    AssetAllocationViewSet,
)

router = DefaultRouter()

router.register(
    r"asset-categories",
    AssetCategoryViewSet,
    basename="management-asset-category",
)

router.register(
    r"assets",
    AssetViewSet,
    basename="management-asset",
)

router.register(
    r"asset-allocations",
    AssetAllocationViewSet,
    basename="management-asset-allocation",
)

urlpatterns = router.urls
