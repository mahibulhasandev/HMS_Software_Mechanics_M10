from django.urls import path, include
from rest_framework.routers import DefaultRouter

from apps.pharmacy.views import (
    MedicineCategoryViewSet,
    SupplierViewSet,
    MedicineViewSet,
    PrescribingMedicineCatalogViewSet,
    MedicineBatchViewSet,
    MedicineSaleViewSet,
    StockTransactionViewSet,
    PharmacyPrescriptionViewSet,
)

router = DefaultRouter()
router.register(r"categories", MedicineCategoryViewSet, basename="pharmacy-category")
router.register(r"suppliers", SupplierViewSet, basename="pharmacy-supplier")
router.register(r"medicines", MedicineViewSet, basename="pharmacy-medicine")
router.register(r"prescribing-catalog", PrescribingMedicineCatalogViewSet, basename="pharmacy-prescribing-catalog")
router.register(r"batches", MedicineBatchViewSet, basename="pharmacy-batch")
router.register(r"sales", MedicineSaleViewSet, basename="pharmacy-sale")
router.register(r"stock-transactions", StockTransactionViewSet, basename="pharmacy-stock-transaction")
router.register(r"prescriptions", PharmacyPrescriptionViewSet, basename="pharmacy-prescription")

urlpatterns = [
    path("", include(router.urls)),
]
