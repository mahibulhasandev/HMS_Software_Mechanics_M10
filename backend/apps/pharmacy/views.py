import uuid
from decimal import Decimal
from django.db import models
from django.db.models import ProtectedError
from django.utils.dateparse import parse_date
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
    IsPharmacyCatalogPermission,
    IsPharmacyStaff,
    IsPharmacistOrAdmin,
    IsPrescribingCatalogReader,
    get_hospital_id_from_request,
)
from apps.pharmacy.serializers import (
    MedicineCategorySerializer,
    ManufacturerSerializer,
    SupplierSerializer,
    MedicineSerializer,
    PrescribingMedicineSerializer,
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
    receive_medicine_batch,
)
from apps.clinic.models import Prescription, PrescriptionItem
from apps.patients.permissions import get_active_employee_for_hospital, get_employee_model_and_enums


class BasePharmacyCatalogViewSet(viewsets.ModelViewSet):
    """Shared hospital-scoped CRUD base for pharmacy catalog entities."""
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsPharmacyCatalogPermission]

    def get_queryset(self):
        qs = super().get_queryset()
        hospital_id = get_hospital_id_from_request(self.request, self)
        if self.request.user.is_superuser:
            return qs.filter(hospital_id=hospital_id) if hospital_id else qs
        if not hospital_id:
            return qs.none()
        return qs.filter(hospital_id=hospital_id)

    def perform_create(self, serializer):
        hospital_id = get_hospital_id_from_request(self.request, self)
        if not hospital_id:
            raise ValidationError({"hospital": "Hospital context is required."})
        target_hospital = serializer.validated_data.get("hospital")
        if target_hospital and str(target_hospital.id) != hospital_id:
            raise ValidationError({"hospital": "Hospital must match the active hospital context."})
        serializer.save(hospital_id=hospital_id)

    def perform_update(self, serializer):
        instance = serializer.instance
        target_hospital = serializer.validated_data.get("hospital")
        if target_hospital and str(target_hospital.id) != str(instance.hospital_id):
            raise ValidationError({"hospital": "Changing hospital ownership is not allowed."})
        serializer.save()

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError:
            raise ValidationError({
                "detail": "Cannot delete this record because related pharmacy records exist. Deactivate it (is_active=False) instead."
            })


class MedicineCategoryViewSet(BasePharmacyCatalogViewSet):
    queryset = MedicineCategory.objects.all()
    serializer_class = MedicineCategorySerializer


class SupplierViewSet(BasePharmacyCatalogViewSet):
    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer


class MedicineViewSet(viewsets.ModelViewSet):
    """
    CRUD management for hospital formulary medicines.
    """
    serializer_class = MedicineSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsPharmacyCatalogPermission]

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
        if not hospital_id:
            raise ValidationError({"hospital": "Hospital is required."})
        if target_hospital and str(target_hospital.id) != hospital_id:
            raise ValidationError({"hospital": "Hospital must match the active hospital context."})
        for relation in ("category", "manufacturer"):
            related = serializer.validated_data.get(relation)
            if related and str(related.hospital_id) != hospital_id:
                raise ValidationError({relation: "Selected record must belong to the active hospital."})
        serializer.save(hospital_id=hospital_id)

    def perform_update(self, serializer):
        instance = serializer.instance
        hospital_id = get_hospital_id_from_request(self.request, self)
        if not self.request.user.is_superuser and (
            not hospital_id or str(instance.hospital_id) != str(hospital_id)
        ):
            raise PermissionDenied("You are not authorized to modify medicines for this hospital.")
        target_hospital = serializer.validated_data.get("hospital")
        if (
            "hospital" in serializer.validated_data
            and target_hospital is not None
            and target_hospital.id != instance.hospital_id
        ):
            raise ValidationError({
                "hospital": "Hospital cannot be changed for an existing medicine."
            })
        for relation in ("category", "manufacturer"):
            related = serializer.validated_data.get(relation)
            if related is not None and related.hospital_id != instance.hospital_id:
                raise ValidationError({
                    relation: "Selected record must belong to the active hospital."
                })
        serializer.save(hospital_id=instance.hospital_id)

    def perform_destroy(self, instance):
        if PrescriptionItem.objects.filter(
            hospital_id=instance.hospital_id,
            medicine_id=instance.id,
        ).exists():
            raise ValidationError(
                {
                    "detail": (
                        "Cannot delete this medicine because it is referenced by prescriptions. "
                        "Deactivate the medicine (is_active=False) instead."
                    )
                }
            )
        try:
            instance.delete()
        except ProtectedError:
            raise ValidationError(
                {
                    "detail": (
                        "Cannot delete this medicine because related batches or inventory records exist. "
                        "Deactivate the medicine (is_active=False) instead."
                    )
                }
            )


class PrescribingMedicineCatalogViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Hospital-scoped read-only prescribing medicine catalog for Doctors,
    Pharmacists, and Hospital Admins. Exposes minimal prescribing fields only.
    """
    serializer_class = PrescribingMedicineSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsPrescribingCatalogReader]

    def get_queryset(self):
        user = self.request.user
        qs = Medicine.objects.filter(is_active=True).order_by("name", "id")
        hospital_id = get_hospital_id_from_request(self.request, self)
        if user.is_superuser:
            return qs.filter(hospital_id=hospital_id) if hospital_id else qs
        if not hospital_id:
            return qs.none()
        return qs.filter(hospital_id=hospital_id)


class MedicineBatchViewSet(viewsets.ModelViewSet):
    """
    Batch and inventory tracking for medicines.
    """
    serializer_class = MedicineBatchSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsPharmacyStaff]
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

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
        hospital_id = get_hospital_id_from_request(self.request, self)
        if not hospital_id:
            raise ValidationError({"hospital": "Hospital context is required."})
        target_hospital = serializer.validated_data.get("hospital")
        if target_hospital and str(target_hospital.id) != hospital_id:
            raise ValidationError({"hospital": "Hospital must match the active hospital context."})
        v = serializer.validated_data
        batch = receive_medicine_batch(
            hospital_id=hospital_id,
            medicine=v.get("medicine"),
            supplier=v.get("supplier"),
            batch_number=v.get("batch_number", ""),
            manufacturing_date=v.get("manufacturing_date"),
            expiry_date=v.get("expiry_date"),
            quantity_received=v.get("quantity_received"),
            quantity_available=v.get("quantity_available"),
            purchase_price=v.get("purchase_price"),
            selling_price=v.get("selling_price"),
        )
        serializer.instance = batch

    def perform_update(self, serializer):
        instance = serializer.instance
        v = serializer.validated_data
        if "hospital" in v and str(v["hospital"].id) != str(instance.hospital_id):
            raise ValidationError({"hospital": "Changing hospital ownership is not allowed."})
        if "medicine" in v and v["medicine"].id != instance.medicine_id:
            raise ValidationError({"medicine": "Changing batch medicine is not allowed."})
        if "quantity_received" in v and v["quantity_received"] != instance.quantity_received:
            raise ValidationError({"quantity_received": "Received quantity cannot be modified directly."})
        if "quantity_available" in v and v["quantity_available"] != instance.quantity_available:
            raise ValidationError({"quantity_available": "Available stock quantity cannot be modified directly."})
        supplier = v.get("supplier")
        if supplier and str(supplier.hospital_id) != str(instance.hospital_id):
            raise ValidationError({"supplier": "Selected supplier must belong to the active hospital."})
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

    @staticmethod
    def _date_filter(query_params, name):
        raw = query_params.get(name)
        if raw is None:
            return None
        parsed = parse_date(raw)
        if parsed is None:
            raise ValidationError({name: "Use a valid date in YYYY-MM-DD format."})
        return parsed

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

        # `date_from` / `date_to` filter prescription creation dates. The
        # consultation-specific variants filter the linked PatientVisit date.
        date_filters = (
            ("date_from", "prescribed_at__date__gte"),
            ("date_to", "prescribed_at__date__lte"),
            ("prescription_date_from", "prescribed_at__date__gte"),
            ("prescription_date_to", "prescribed_at__date__lte"),
            ("consultation_date_from", "consultation__patient_visit__visit_date__date__gte"),
            ("consultation_date_to", "consultation__patient_visit__visit_date__date__lte"),
        )
        parsed_dates = {}
        for parameter, lookup in date_filters:
            parsed = self._date_filter(self.request.query_params, parameter)
            if parsed is not None:
                qs = qs.filter(**{lookup: parsed})
                parsed_dates[parameter] = parsed
        for start_key, end_key in (
            ("date_from", "date_to"),
            ("prescription_date_from", "prescription_date_to"),
            ("consultation_date_from", "consultation_date_to"),
        ):
            if parsed_dates.get(start_key) and parsed_dates.get(end_key) and parsed_dates[start_key] > parsed_dates[end_key]:
                raise ValidationError({end_key: "Must be on or after the corresponding start date."})

        dispensing_status = self.request.query_params.get("dispensing_status")
        if dispensing_status:
            valid_statuses = {"pending", "partially_dispensed", "fully_dispensed", "no_items"}
            if dispensing_status not in valid_statuses:
                raise ValidationError({"dispensing_status": f"Choose one of: {', '.join(sorted(valid_statuses))}."})

            completed_items = MedicineSaleItem.objects.filter(
                prescription_item__prescription_id=models.OuterRef("pk"),
                sale__status=MedicineSale.Status.COMPLETED,
            )
            dispensed_for_item = MedicineSaleItem.objects.filter(
                prescription_item_id=models.OuterRef("pk"),
                sale__status=MedicineSale.Status.COMPLETED,
            ).order_by().values("prescription_item_id").annotate(
                total=models.Sum("quantity")
            ).values("total")[:1]
            incomplete_items = PrescriptionItem.objects.filter(
                prescription_id=models.OuterRef("pk")
            ).annotate(
                _dispensed=models.Subquery(dispensed_for_item)
            ).filter(
                models.Q(_dispensed__isnull=True) | models.Q(_dispensed__lt=models.F("quantity"))
            )
            qs = qs.annotate(
                _has_items=models.Exists(PrescriptionItem.objects.filter(prescription_id=models.OuterRef("pk"))),
                _has_dispensed_items=models.Exists(completed_items),
                _has_incomplete_items=models.Exists(incomplete_items),
            )
            if dispensing_status == "no_items":
                qs = qs.filter(_has_items=False)
            elif dispensing_status == "pending":
                qs = qs.filter(_has_items=True, _has_dispensed_items=False)
            elif dispensing_status == "partially_dispensed":
                qs = qs.filter(_has_dispensed_items=True, _has_incomplete_items=True)
            else:
                qs = qs.filter(_has_items=True, _has_incomplete_items=False)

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
