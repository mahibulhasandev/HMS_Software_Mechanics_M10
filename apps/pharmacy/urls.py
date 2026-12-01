from django.urls import path, include
from rest_framework.routers import DefaultRouter

from apps.pharmacy.views import (
    MedicineViewSet,
    MedicineBatchViewSet,
    MedicineSaleViewSet,
    StockTransactionViewSet,
    PharmacyPrescriptionViewSet,
)

router = DefaultRouter()
router.register(r"medicines", MedicineViewSet, basename="pharmacy-medicine")
router.register(r"batches", MedicineBatchViewSet, basename="pharmacy-batch")
router.register(r"sales", MedicineSaleViewSet, basename="pharmacy-sale")
router.register(r"stock-transactions", StockTransactionViewSet, basename="pharmacy-stock-transaction")
router.register(r"prescriptions", PharmacyPrescriptionViewSet, basename="pharmacy-prescription")

urlpatterns = [
    path("", include(router.urls)),
]
