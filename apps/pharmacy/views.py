import uuid
from decimal import Decimal
from django.db import models
from rest_framework import viewsets, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError, PermissionDenied, NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.pharmacy.models import (
    MedicineCategory,
    Manufacturer,
    Supplier,
    Medicine,
    MedicineBatch,
    MedicineSale,
    MedicineSaleItem,
    StockTransaction,
)
from apps.pharmacy.permissions import (
    IsPharmacyStaff,
    IsPharmacistOrAdmin,
    get_hospital_id_from_request,
)
from apps.pharmacy.serializers import (
    MedicineCategorySerializer,
    ManufacturerSerializer,
    SupplierSerializer,
    MedicineSerializer,
    MedicineBatchSerializer,
    MedicineSaleSerializer,
    MedicineSaleItemSerializer,
    StockTransactionSerializer,
    PharmacyPrescriptionSerializer,
    DispenseRequestSerializer,
)
from apps.pharmacy.services import (
    dispense_prescription,
    get_prescription_dispensing_summary,
)
from apps.clinic.models import Prescription, PrescriptionItem
from apps.patients.permissions import get_active_employee_for_hospital, get_employee_model_and_enums


class MedicineViewSet(viewsets.ModelViewSet):
    """
    CRUD management for hospital formulary medicines.
    """
    serializer_class = MedicineSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsPharmacyStaff]

    def get_queryset(self):
        user = self.request.user
        qs = Medicine.objects.select_related("hospital", "category", "manufacturer").prefetch_related("batches").all()
        hospital_id = get_hospital_id_from_request(self.request, self)

        if user.is_superuser:
            if hospital_id:
                return qs.filter(hospital_id=hospital_id)
            return qs

        if not hospital_id:
            return qs.none()

        return qs.filter(hospital_id=hospital_id)

    def perform_create(self, serializer):
        hospital_id = get_hospital_id_from_request(self.request, self)
        target_hospital = serializer.validated_data.get("hospital")
        if not target_hospital and not hospital_id:
            raise ValidationError({"hospital": "Hospital is required."})
        serializer.save()


class MedicineBatchViewSet(viewsets.ModelViewSet):
    """
    Batch and inventory tracking for medicines.
    """
    serializer_class = MedicineBatchSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsPharmacyStaff]

    def get_queryset(self):
        user = self.request.user
        qs = MedicineBatch.objects.select_related("hospital", "medicine", "supplier").all()
        hospital_id = get_hospital_id_from_request(self.request, self)

        if user.is_superuser:
            if hospital_id:
                return qs.filter(hospital_id=hospital_id)
            return qs

        if not hospital_id:
            return qs.none()

        qs = qs.filter(hospital_id=hospital_id)
        medicine_id = self.request.query_params.get("medicine") or self.request.query_params.get("medicine_id")
        if medicine_id:
            qs = qs.filter(medicine_id=medicine_id)
        return qs

    def perform_create(self, serializer):
        serializer.save()


class MedicineSaleViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Read-only audit view of completed medicine dispensing sales.
    """
    serializer_class = MedicineSaleSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsPharmacyStaff]

    def get_queryset(self):
        user = self.request.user
        qs = MedicineSale.objects.select_related("hospital", "patient", "prescription").prefetch_related("items", "items__batch", "items__batch__medicine").all()
        hospital_id = get_hospital_id_from_request(self.request, self)

        if user.is_superuser:
            if hospital_id:
                return qs.filter(hospital_id=hospital_id)
            return qs

        if not hospital_id:
            return qs.none()

        qs = qs.filter(hospital_id=hospital_id)
        prescription_id = self.request.query_params.get("prescription")
        if prescription_id:
            qs = qs.filter(prescription_id=prescription_id)
        return qs


class StockTransactionViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Stock ledger audit trail.
    """
    serializer_class = StockTransactionSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsPharmacyStaff]

    def get_queryset(self):
        user = self.request.user
        qs = StockTransaction.objects.select_related("hospital", "batch", "batch__medicine").all()
        hospital_id = get_hospital_id_from_request(self.request, self)

        if user.is_superuser:
            if hospital_id:
                return qs.filter(hospital_id=hospital_id)
            return qs

        if not hospital_id:
            return qs.none()

        return qs.filter(hospital_id=hospital_id)


class PharmacyPrescriptionViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Pharmacy-facing Prescription API:
    - Lists eligible prescriptions for dispensing belonging to the staff's hospital.
    - Provides real-time dispensing summary per prescription and item.
    - Allows filtering by status ('pending', 'partially_dispensed', 'fully_dispensed').
    - Endpoint /dispense/ to dispense prescribed medications, deduct inventory, and record sales.
    """
    serializer_class = PharmacyPrescriptionSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsPharmacistOrAdmin]

    def get_queryset(self):
        user = self.request.user
        qs = Prescription.objects.select_related(
            "hospital",
            "consultation",
            "consultation__doctor",
            "consultation__patient_visit",
            "consultation__patient_visit__patient",
        ).prefetch_related(
            "items",
            "medicine_sales",
            "medicine_sales__items",
        ).all()

        hospital_id = get_hospital_id_from_request(self.request, self)
        if not hospital_id and not user.is_superuser:
            return qs.none()

        if user.is_superuser:
            if hospital_id:
                qs = qs.filter(hospital_id=hospital_id)
        else:
            employee = get_active_employee_for_hospital(user, hospital_id)
            if not employee or employee.role not in {"hospital_admin", "pharmacist"}:
                return qs.none()
            qs = qs.filter(hospital_id=hospital_id)

        # Filter by consultation completed status
        completed_only = self.request.query_params.get("completed_only", "true").lower() in ("true", "1")
        if completed_only:
            qs = qs.filter(
                models.Q(consultation__status="completed")
                | models.Q(consultation__appointment__status="completed")
                | models.Q(consultation__patient_visit__status="completed")
            )

        return qs

    @action(detail=True, methods=["get"], url_path="dispensing-status")
    def dispensing_status(self, request, pk=None):
        """
        Returns real-time dispensing status and remaining quantities for the prescription.
        """
        prescription = self.get_object()
        summary = get_prescription_dispensing_summary(prescription)
        return Response(summary, status=status.HTTP_200_OK)

    @action(detail=False, methods=["post"], url_path="dispense")
    def dispense(self, request):
        """
        Dispense medicines for a prescription:
        Payload:
        {
            "prescription_id": "<uuid>",
            "items": [
                {
                    "prescription_item_id": "<uuid>",
                    "batch_id": "<uuid>",
                    "quantity": 2,
                    "unit_price": "10.00",   # optional, defaults to batch selling price
                    "discount": "0.00"       # optional
                }
            ],
            "discount": "0.00",              # optional overall discount
            "notes": "Patient instructions", # optional
            "sale_number": "OPTIONAL-CODE",  # optional
            "invoice_id": "<uuid>"           # optional
        }
        """
        hospital_id = get_hospital_id_from_request(request, self)
        if not hospital_id:
            raise ValidationError({"hospital_id": "Hospital context is required."})

        # Permission check
        if not request.user.is_superuser:
            employee = get_active_employee_for_hospital(request.user, hospital_id)
            if not employee or employee.role not in {"hospital_admin", "pharmacist"}:
                raise PermissionDenied("Only pharmacists and hospital admins can dispense medications.")

        serializer = DispenseRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        sale = dispense_prescription(
            prescription_id=data["prescription_id"],
            hospital_id=hospital_id,
            items_data=data["items"],
            discount=data.get("discount", Decimal("0.00")),
            notes=data.get("notes", ""),
            sale_number=data.get("sale_number"),
            invoice_id=data.get("invoice_id"),
        )

        sale_serializer = MedicineSaleSerializer(sale)
        return Response(sale_serializer.data, status=status.HTTP_201_CREATED)
