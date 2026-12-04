
from django.urls import path
from rest_framework.routers import DefaultRouter


from .views import (
    ManufacturerViewSet,
    MedicineBatchViewSet,
    StockTransactionViewSet,
    MedicineSaleViewSet,
    MedicineCategoryViewSet,
    MedicineViewSet,
    SupplierViewSet,
    PurchaseViewSet,
    StockAdjustmentAPIView,
    PharmacyDashboardAPIView,
    PharmacyStockSummaryAPIView,
    PharmacyLowStockAPIView,
    PharmacyExpiryReportAPIView,
    PharmacySalesReportAPIView,
    MedicineSaleReturnAPIView,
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

router.register(
    r"suppliers",
    SupplierViewSet,
    basename="supplier",
)

router.register(
    r"purchases",
    PurchaseViewSet,
    basename="purchase",
)

router.register(
    r"manufacturers",
    ManufacturerViewSet,
    basename="manufacturer",
)

router.register(
    r"medicine-batches",
    MedicineBatchViewSet,
    basename="medicine-batch",
)

router.register(
    r"stock-transactions",
    StockTransactionViewSet,
    basename="stock-transaction",
)

router.register(
    r"sales",
    MedicineSaleViewSet,
    basename="medicine-sale",
)


urlpatterns = router.urls + [
    path(
        "dashboard/",
        PharmacyDashboardAPIView.as_view(),
        name="pharmacy-dashboard",
    ),
    path(
        "stock-summary/",
        PharmacyStockSummaryAPIView.as_view(),
        name="pharmacy-stock-summary",
    ),
    path(
        "low-stock/",
        PharmacyLowStockAPIView.as_view(),
        name="pharmacy-low-stock",
    ),
    path(
        "expiry-report/",
        PharmacyExpiryReportAPIView.as_view(),
        name="pharmacy-expiry-report",
    ),
    path(
        "sales-report/",
        PharmacySalesReportAPIView.as_view(),
        name="pharmacy-sales-report",
    ),
    path(
        "stock-adjustment/",
        StockAdjustmentAPIView.as_view(),
        name="pharmacy-stock-adjustment",
    ),
    path(
    "sales/<uuid:sale_id>/return/",
    MedicineSaleReturnAPIView.as_view(),
    name="medicine-sale-return",
),
]
