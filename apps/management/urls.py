from rest_framework.routers import DefaultRouter

from apps.management.views import (
    AssetCategoryViewSet,
    AssetViewSet,
    AssetAllocationViewSet,
)

router = DefaultRouter()

router.register(
    "asset-categories",
    AssetCategoryViewSet,
    basename="asset-category",
)

router.register(
    "assets",
    AssetViewSet,
    basename="asset",
)

router.register(
    "asset-allocations",
    AssetAllocationViewSet,
    basename="asset-allocation",
)

urlpatterns = router.urls