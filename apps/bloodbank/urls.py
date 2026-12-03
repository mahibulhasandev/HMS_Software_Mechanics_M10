from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    BloodDonationViewSet,
    BloodDonorViewSet,
    BloodGroupViewSet,
    BloodIssueViewSet,
    BloodRequestItemViewSet,
    BloodRequestResponseItemViewSet,
    BloodRequestResponseViewSet,
    BloodRequestViewSet,
    BloodScreeningTestViewSet,
    BloodTransferItemViewSet,
    BloodTransferViewSet,
    BloodUnitViewSet,
    CrossmatchTestViewSet,
    HospitalConnectionViewSet,
)

router = DefaultRouter()
router.register(r"blood-groups", BloodGroupViewSet, basename="blood-group")
router.register(r"donors", BloodDonorViewSet, basename="blood-donor")
router.register(r"donations", BloodDonationViewSet, basename="blood-donation")
router.register(r"units", BloodUnitViewSet, basename="blood-unit")
router.register(r"screening-tests", BloodScreeningTestViewSet, basename="blood-screening-test")
router.register(r"requests", BloodRequestViewSet, basename="blood-request")
router.register(r"request-items", BloodRequestItemViewSet, basename="blood-request-item")
router.register(r"crossmatches", CrossmatchTestViewSet, basename="crossmatch-test")
router.register(r"issues", BloodIssueViewSet, basename="blood-issue")
router.register(r"connections", HospitalConnectionViewSet, basename="hospital-connection")
router.register(r"request-responses", BloodRequestResponseViewSet, basename="blood-request-response")
router.register(
    r"request-response-items",
    BloodRequestResponseItemViewSet,
    basename="blood-request-response-item",
)
router.register(r"transfers", BloodTransferViewSet, basename="blood-transfer")
router.register(r"transfer-items", BloodTransferItemViewSet, basename="blood-transfer-item")

urlpatterns = [
    path("", include(router.urls)),
]
