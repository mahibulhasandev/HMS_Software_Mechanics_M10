
from rest_framework import viewsets
from rest_framework.exceptions import ValidationError

from apps.management.models import (
    AssetCategory,
    Asset,
    AssetAllocation,
)

from apps.management.serializers import (
    AssetCategorySerializer,
    AssetSerializer,
    AssetAllocationSerializer,
)

from apps.core.permissions import IsHospitalAdminOrReadOnlyStaff


class HospitalScopedViewSet(viewsets.ModelViewSet):
    permission_classes = [IsHospitalAdminOrReadOnlyStaff]

    def get_hospital_id(self):
        return (
            self.request.headers.get("X-Hospital-ID")
            or self.request.query_params.get("hospital")
        )

    def get_queryset(self):
        hospital_id = self.get_hospital_id()

        if not hospital_id:
            return self.queryset.none()

        return self.queryset.filter(hospital_id=hospital_id)

    def get_required_hospital_id(self):
        hospital_id = self.get_hospital_id()

        if not hospital_id:
            raise ValidationError({
                "hospital": "X-Hospital-ID header is required."
            })

        return hospital_id


class AssetCategoryViewSet(HospitalScopedViewSet):
    queryset = AssetCategory.objects.all()
    serializer_class = AssetCategorySerializer

    def perform_create(self, serializer):
        serializer.save(
            hospital_id=self.get_required_hospital_id()
        )


class AssetViewSet(HospitalScopedViewSet):
    queryset = Asset.objects.all()
    serializer_class = AssetSerializer

    def perform_create(self, serializer):
        serializer.save(
            hospital_id=self.get_required_hospital_id()
        )


class AssetAllocationViewSet(HospitalScopedViewSet):
    queryset = AssetAllocation.objects.all()
    serializer_class = AssetAllocationSerializer

    def perform_create(self, serializer):
        serializer.save(
            hospital_id=self.get_required_hospital_id(),
            allocated_by=self.request.user,
        )
