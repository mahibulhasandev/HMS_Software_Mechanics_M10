from rest_framework.routers import DefaultRouter

from apps.management.views import (
    AssetCategoryViewSet,
    AssetViewSet,
    AssetAllocationViewSet,
)

router = DefaultRouter()

router.register(
    r"asset-categories",
    AssetCategoryViewSet,
    basename="asset-category",
)

router.register(
    r"assets",
    AssetViewSet,
    basename="asset",
)

router.register(
    r"asset-allocations",
    AssetAllocationViewSet,
    basename="asset-allocation",
)

urlpatterns = router.urls