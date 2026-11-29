
from django.db import transaction
from django.utils import timezone

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError

from apps.management.models import (
    AssetCategory,
    Asset,
    AssetAllocation,
)
from apps.management.api.permissions import IsHospitalManagementAdmin
from apps.management.api.serializers import (
    AssetCategorySerializer,
    AssetSerializer,
    AssetAllocationSerializer,
)


class AssetCategoryViewSet(viewsets.ModelViewSet):
    serializer_class = AssetCategorySerializer
    permission_classes = [IsHospitalManagementAdmin]

    def get_queryset(self):
        queryset = AssetCategory.objects.filter(
            hospital_id=self.request.management_hospital_id
        )

        active = self.request.query_params.get("is_active")
        if active in ("true", "false"):
            queryset = queryset.filter(is_active=(active == "true"))

        return queryset

    def perform_create(self, serializer):
        serializer.save(
            hospital_id=self.request.management_hospital_id
        )


class AssetViewSet(viewsets.ModelViewSet):
    serializer_class = AssetSerializer
    permission_classes = [IsHospitalManagementAdmin]
    filter_backends = [SearchFilter]
    search_fields = ["name", "asset_code", "serial_number"]

    def get_queryset(self):
        queryset = Asset.objects.filter(
            hospital_id=self.request.management_hospital_id
        ).select_related("category")

        asset_status = self.request.query_params.get("status")
        category_id = self.request.query_params.get("category")

        if asset_status:
            queryset = queryset.filter(status=asset_status)

        if category_id:
            queryset = queryset.filter(category_id=category_id)

        return queryset

    def perform_create(self, serializer):
        serializer.save(
            hospital_id=self.request.management_hospital_id
        )


class AssetAllocationViewSet(viewsets.ModelViewSet):
    serializer_class = AssetAllocationSerializer
    permission_classes = [IsHospitalManagementAdmin]

    # Allocation records cannot be edited or deleted through this API.
    # Use the return action to close an allocation.
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        return AssetAllocation.objects.filter(
            hospital_id=self.request.management_hospital_id
        ).select_related(
            "asset",
            "employee",
            "department",
            "allocated_by",
        )

    def perform_create(self, serializer):
        hospital_id = self.request.management_hospital_id
        asset_id = serializer.validated_data["asset"].pk

        with transaction.atomic():
            asset = Asset.objects.select_for_update().get(
                pk=asset_id,
                hospital_id=hospital_id,
            )

            if asset.status != Asset.Status.AVAILABLE:
                raise ValidationError(
                    {"asset": "This asset is not available for allocation."}
                )

            active_allocation_exists = AssetAllocation.objects.filter(
                asset=asset,
                returned_at__isnull=True,
            ).exists()

            if active_allocation_exists:
                raise ValidationError(
                    {"asset": "This asset already has an active allocation."}
                )

            allocation = serializer.save(
                hospital_id=hospital_id,
                asset=asset,
                allocated_by=self.request.user,
            )

            asset.status = Asset.Status.ALLOCATED
            asset.save(update_fields=["status", "updated_at"])

    @action(detail=True, methods=["post"], url_path="return")
    def return_asset(self, request, pk=None):
        with transaction.atomic():
            allocation = self.get_object()

            allocation = AssetAllocation.objects.select_for_update().get(
                pk=allocation.pk,
                hospital_id=request.management_hospital_id,
            )

            if allocation.returned_at is not None:
                return Response(
                    {"detail": "This asset has already been returned."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            asset = Asset.objects.select_for_update().get(
                pk=allocation.asset_id,
                hospital_id=request.management_hospital_id,
            )

            allocation.returned_at = timezone.now()
            allocation.save(update_fields=["returned_at"])

            # Do not overwrite maintenance or retired status.
            if asset.status == Asset.Status.ALLOCATED:
                asset.status = Asset.Status.AVAILABLE
                asset.save(update_fields=["status", "updated_at"])

        return Response(
            self.get_serializer(allocation).data,
            status=status.HTTP_200_OK,
        )
