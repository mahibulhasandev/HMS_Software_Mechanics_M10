from django.db.models import ProtectedError

from rest_framework import status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.patients.permissions import get_employee_model_and_enums

from datetime import timedelta

from django.db.models import Sum
from django.utils import timezone

from rest_framework.views import APIView
from rest_framework.filters import SearchFilter
from django.db import transaction
from .models import MedicineSaleReturn
from .serializers import MedicineSaleReturnSerializer
from .services import return_medicine_sale

from .models import (
    MedicineCategory,
    Medicine,
    Supplier,
    Manufacturer,
    MedicineBatch,
    StockTransaction,
    MedicineSale,
    Purchase,
)
from .serializers import (
    MedicineCategorySerializer,
    MedicineSerializer,
    SupplierSerializer,
    ManufacturerSerializer,
    MedicineBatchSerializer,
    StockTransactionSerializer,
    MedicineSaleSerializer,
    PurchaseSerializer,
)
from .permissions import IsPharmacyStaff
from .services import (
    receive_purchase_order,
    create_sale as create_medicine_sale,
)


class PharmacyBaseViewSet(viewsets.ModelViewSet):

    authentication_classes = [SessionAuthentication]

    permission_classes = [
        IsAuthenticated,
        IsPharmacyStaff,
    ]

    def get_hospital_queryset(self, model):
        user = self.request.user
        queryset = model.objects.all()

        hospital_id = (
            self.request.headers.get("X-Hospital-ID")
            or self.request.query_params.get("hospital")
        )

        if user.is_superuser:
            if hospital_id:
                return queryset.filter(hospital_id=hospital_id)
            return queryset

        Employee, EmployeeRole, ApprovalStatus, EmploymentStatus = (
            get_employee_model_and_enums()
        )

        if not Employee:
            return queryset.none()

        allowed_roles = [
            EmployeeRole.HOSPITAL_ADMIN,
            EmployeeRole.PHARMACIST,
        ]

        employees = Employee.objects.filter(
            user=user,
            role__in=allowed_roles,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        if hospital_id:
            employees = employees.filter(hospital_id=hospital_id)

        hospital_ids = employees.values_list(
            "hospital_id",
            flat=True,
        )

        return queryset.filter(hospital_id__in=hospital_ids)
class ManufacturerViewSet(PharmacyBaseViewSet):

    serializer_class = ManufacturerSerializer
    filter_backends = [SearchFilter]
    search_fields = [
    "name",
    "country",
]


    def get_queryset(self):
        return (
            self.get_hospital_queryset(Manufacturer)
            .select_related("hospital")

        )


class MedicineBatchViewSet(PharmacyBaseViewSet):

    serializer_class = MedicineBatchSerializer
    filter_backends = [SearchFilter]
    search_fields = [
    "batch_number",
    "medicine__name",
]

    def get_queryset(self):
        return (
            self.get_hospital_queryset(MedicineBatch)
            .select_related(
                "hospital",
                "medicine",
                "supplier",
            )
        )

    def get_serializer(self, *args, **kwargs):
        if self.action in ["update", "partial_update"]:
            kwargs["partial"] = True

        return super().get_serializer(*args, **kwargs)

from rest_framework.decorators import action


class MedicineSaleViewSet(PharmacyBaseViewSet):

    serializer_class = MedicineSaleSerializer

    def get_queryset(self):
        return (
            self.get_hospital_queryset(MedicineSale)
            .select_related(
                "hospital",
                "patient",
                "prescription",
            )
            .prefetch_related("items")
        )

    @action(detail=False, methods=["post"], url_path="create")
    def create_sale(self, request):

        # Determine hospital securely.
        if request.user.is_superuser:
            hospital_id = (
                request.headers.get("X-Hospital-ID")
                or request.data.get("hospital")
            )

            if not hospital_id:
                raise ValidationError({
                    "hospital": "Hospital ID is required."
                })

        else:
            employee = getattr(request, "active_employee", None)

            if not employee:
                raise ValidationError({
                    "hospital": "No active hospital employee found."
                })

            hospital_id = employee.hospital_id

            submitted_hospital = request.data.get("hospital")

            if (
                submitted_hospital
                and str(submitted_hospital) != str(hospital_id)
            ):
                raise ValidationError({
                    "hospital": "You cannot create a sale for another hospital."
                })

        # Resolve hospital model from MedicineSale relation.
        Hospital = (
            MedicineSale._meta
            .get_field("hospital")
            .remote_field.model
        )

        try:
            hospital = Hospital.objects.get(pk=hospital_id)
        except Hospital.DoesNotExist:
            raise ValidationError({
                "hospital": "Hospital not found."
            })

        # Validate items.
        items = request.data.get("items")

        if not isinstance(items, list) or not items:
            raise ValidationError({
                "items": "At least one medicine item is required."
            })

        for index, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                raise ValidationError({
                    "items": f"Invalid item at position {index}."
                })

            if not item.get("medicine_id"):
                raise ValidationError({
                    "items": f"Medicine ID is required for item {index}."
                })

            if not item.get("quantity"):
                raise ValidationError({
                    "items": f"Quantity is required for item {index}."
                })

        # Resolve optional patient.
        patient = None
        patient_id = request.data.get("patient")

        if patient_id:
            Patient = (
                MedicineSale._meta
                .get_field("patient")
                .remote_field.model
            )

            try:
                patient = Patient.objects.get(
                    pk=patient_id,
                    hospital=hospital,
                )
            except Patient.DoesNotExist:
                raise ValidationError({
                    "patient": "Patient not found in this hospital."
                })

        # Resolve optional prescription.
        prescription = None
        prescription_id = request.data.get("prescription")

        if prescription_id:
            Prescription = (
                MedicineSale._meta
                .get_field("prescription")
                .remote_field.model
            )

            try:
                prescription = Prescription.objects.get(
                    pk=prescription_id,
                    hospital=hospital,
                )
            except Prescription.DoesNotExist:
                raise ValidationError({
                    "prescription": "Prescription not found in this hospital."
                })

        # Create sale using the pharmacy service.
        sale = create_medicine_sale(
            hospital=hospital,
            items=items,
            patient=patient,
            prescription=prescription,
            notes=request.data.get("notes", ""),
        )

        serializer = self.get_serializer(sale)

        return Response(
            serializer.data,
            status=status.HTTP_201_CREATED,
        )

class StockTransactionViewSet(PharmacyBaseViewSet):

    serializer_class = StockTransactionSerializer

    http_method_names = ["get", "head", "options"]

    def get_queryset(self):
        return (
            self.get_hospital_queryset(StockTransaction)
            .select_related(
                "hospital",
                "batch",
                "batch__medicine",
            )
        )

class StockAdjustmentAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPharmacyStaff]

    def post(self, request):
        hospital_id = request.headers.get("X-Hospital-ID")

        batch_id = request.data.get("batch_id")
        quantity_change = request.data.get("quantity_change")
        notes = request.data.get("notes", "")

        if not hospital_id or not batch_id or quantity_change is None:
            return Response(
                {"error": "hospital_id, batch_id and quantity_change are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            quantity_change = int(quantity_change)
        except (TypeError, ValueError):
            return Response(
                {"error": "quantity_change must be an integer."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if quantity_change == 0:
            return Response(
                {"error": "quantity_change cannot be zero."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            batch = MedicineBatch.objects.select_for_update().filter(
                id=batch_id,
                hospital_id=hospital_id,
            ).first()

            if not batch:
                return Response(
                    {"error": "Medicine batch not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            new_quantity = batch.quantity_available + quantity_change

            if new_quantity < 0:
                return Response(
                    {"error": "Insufficient stock for this adjustment."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            batch.quantity_available = new_quantity
            batch.save(update_fields=["quantity_available"])

            stock_transaction = StockTransaction.objects.create(
                hospital_id=hospital_id,
                batch=batch,
                transaction_type=StockTransaction.TransactionType.ADJUSTMENT,
                quantity_change=quantity_change,
                reference_number=f"ADJ-{batch.id}",
                notes=notes,
            )

        return Response(
            {
                "message": "Stock adjusted successfully.",
                "new_quantity": batch.quantity_available,
                "transaction_id": str(stock_transaction.id),
            },
            status=status.HTTP_200_OK,
        )


class MedicineCategoryViewSet(PharmacyBaseViewSet):

    serializer_class = MedicineCategorySerializer
    filter_backends = [SearchFilter]
    search_fields = ["name"]

    def get_queryset(self):
        return self.get_hospital_queryset(MedicineCategory)

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError:
            raise ValidationError({
                "detail": (
                    "This category cannot be deleted because "
                    "medicines are linked to it."
                )
            })


class MedicineViewSet(PharmacyBaseViewSet):


    serializer_class = MedicineSerializer
    filter_backends = [SearchFilter]
    search_fields = [
    "name",
    "generic_name",
    "medicine_code",
    "strength",
]


    def get_queryset(self):
        return self.get_hospital_queryset(Medicine)

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError:
            raise ValidationError({
                "detail": (
                    "This medicine cannot be deleted because "
                    "it is linked to other pharmacy records."
                )
            })


class SupplierViewSet(PharmacyBaseViewSet):

    serializer_class = SupplierSerializer
    filter_backends = [SearchFilter]
    search_fields = [
    "name",
    "contact_person",
    "phone",
    "email",
]

    def get_queryset(self):
        return self.get_hospital_queryset(Supplier)

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError:
            raise ValidationError({
                "detail": (
                    "This supplier cannot be deleted because "
                    "purchase or batch records are linked to it."
                )
            })


class PurchaseViewSet(PharmacyBaseViewSet):

    serializer_class = PurchaseSerializer


    def get_queryset(self):
        return (
            self.get_hospital_queryset(Purchase)
            .select_related("supplier", "hospital")
            .prefetch_related("items")
        )

    @action(detail=True, methods=["post"])
    def receive(self, request, pk=None):

        purchase = self.get_object()

        purchase = receive_purchase_order(purchase.id)

        serializer = self.get_serializer(purchase)

        return Response(serializer.data)
    @action(
        detail=True,
        methods=["post"],
        url_path="cancel",
    )
    def cancel(self, request, pk=None):
        purchase = self.get_object()

        if purchase.status != Purchase.Status.DRAFT:
            return Response(
                {
                    "error": "Only draft purchases can be cancelled."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        purchase.status = Purchase.Status.CANCELLED
        purchase.save(update_fields=["status"])

        serializer = self.get_serializer(purchase)

        return Response({
            "message": "Purchase cancelled successfully.",
            "purchase": serializer.data,
        })



# ==========================================================
# PHARMACY REPORTING APIs
# ==========================================================

class PharmacyReportBaseAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPharmacyStaff]

    def get_hospital_id(self, request):
        hospital_id = (
            request.headers.get("X-Hospital-ID")
            or request.query_params.get("hospital")
        )

        if not hospital_id:
            return None, Response(
                {"error": "X-Hospital-ID header is required."},
                status=400,
            )

        return hospital_id, None


class PharmacyDashboardAPIView(PharmacyReportBaseAPIView):

    def get(self, request):
        hospital_id, error = self.get_hospital_id(request)
        if error:
            return error

        today = timezone.localdate()

        medicines = Medicine.objects.filter(
            hospital_id=hospital_id,
            is_active=True,
        )

        suppliers = Supplier.objects.filter(
            hospital_id=hospital_id,
            is_active=True,
        )

        purchases = Purchase.objects.filter(
            hospital_id=hospital_id,
        )

        sales = MedicineSale.objects.filter(
            hospital_id=hospital_id,
            status=MedicineSale.Status.COMPLETED,
        )

        total_stock = MedicineBatch.objects.filter(
            hospital_id=hospital_id,
        ).aggregate(total=Sum("quantity_available"))["total"] or 0

        expired_batches = MedicineBatch.objects.filter(
            hospital_id=hospital_id,
            expiry_date__lt=today,
            quantity_available__gt=0,
        ).count()

        near_expiry_batches = MedicineBatch.objects.filter(
            hospital_id=hospital_id,
            expiry_date__gte=today,
            expiry_date__lte=today + timedelta(days=30),
            quantity_available__gt=0,
        ).count()

        return Response({
            "total_medicines": medicines.count(),
            "total_suppliers": suppliers.count(),
            "total_purchases": purchases.count(),
            "total_completed_sales": sales.count(),
            "total_stock_units": total_stock,
            "expired_batches": expired_batches,
            "near_expiry_batches": near_expiry_batches,
        })


class PharmacyStockSummaryAPIView(PharmacyReportBaseAPIView):

    def get(self, request):
        hospital_id, error = self.get_hospital_id(request)
        if error:
            return error

        batches = MedicineBatch.objects.filter(
            hospital_id=hospital_id,
        )

        summary = batches.aggregate(
            total_batches=Sum("quantity_received"),
            available_stock=Sum("quantity_available"),
        )

        return Response({
            "total_received_units": summary["total_batches"] or 0,
            "available_stock_units": summary["available_stock"] or 0,
            "batch_count": batches.count(),
        })


class PharmacyLowStockAPIView(PharmacyReportBaseAPIView):

    def get(self, request):
        hospital_id, error = self.get_hospital_id(request)
        if error:
            return error

        medicines = Medicine.objects.filter(
            hospital_id=hospital_id,
            is_active=True,
        )

        low_stock = []

        for medicine in medicines:
            available = MedicineBatch.objects.filter(
                hospital_id=hospital_id,
                medicine=medicine,
                expiry_date__gte=timezone.localdate(),
            ).aggregate(
                total=Sum("quantity_available")
            )["total"] or 0

            if available <= medicine.reorder_level:
                low_stock.append({
                    "medicine_id": str(medicine.id),
                    "medicine_code": medicine.medicine_code,
                    "medicine_name": medicine.name,
                    "reorder_level": medicine.reorder_level,
                    "available_stock": available,
                })

        return Response({
            "count": len(low_stock),
            "results": low_stock,
        })


class PharmacyExpiryReportAPIView(PharmacyReportBaseAPIView):

    def get(self, request):
        hospital_id, error = self.get_hospital_id(request)
        if error:
            return error

        try:
            days = int(request.query_params.get("days", 30))
        except (TypeError, ValueError):
            return Response(
                {"error": "days must be a valid integer."},
                status=400,
            )

        if days < 1 or days > 365:
            return Response(
                {"error": "days must be between 1 and 365."},
                status=400,
            )

        today = timezone.localdate()

        batches = MedicineBatch.objects.filter(
            hospital_id=hospital_id,
            quantity_available__gt=0,
            expiry_date__lte=today + timedelta(days=days),
        ).select_related("medicine").order_by("expiry_date")

        results = []

        for batch in batches:
            results.append({
                "batch_id": str(batch.id),
                "medicine_name": batch.medicine.name,
                "batch_number": batch.batch_number,
                "expiry_date": batch.expiry_date,
                "quantity_available": batch.quantity_available,
                "expired": batch.expiry_date < today,
            })

        return Response({
            "days": days,
            "count": len(results),
            "results": results,
        })


class PharmacySalesReportAPIView(PharmacyReportBaseAPIView):

    def get(self, request):
        hospital_id, error = self.get_hospital_id(request)
        if error:
            return error

        sales = MedicineSale.objects.filter(
            hospital_id=hospital_id,
            status=MedicineSale.Status.COMPLETED,
        )

        date_from = request.query_params.get("date_from")
        date_to = request.query_params.get("date_to")

        if date_from:
            try:
                date_from = timezone.datetime.strptime(
                    date_from, "%Y-%m-%d"
                ).date()
            except ValueError:
                return Response(
                    {"error": "date_from format must be YYYY-MM-DD."},
                    status=400,
                )
            sales = sales.filter(sale_date__date__gte=date_from)

        if date_to:
            try:
                date_to = timezone.datetime.strptime(
                    date_to, "%Y-%m-%d"
                ).date()
            except ValueError:
                return Response(
                    {"error": "date_to format must be YYYY-MM-DD."},
                    status=400,
                )
            sales = sales.filter(sale_date__date__lte=date_to)

        if date_from and date_to and date_from > date_to:
            return Response(
                {"error": "date_from cannot be after date_to."},
                status=400,
            )

        summary = sales.aggregate(
            total_sales=Sum("total_amount"),
            total_discount=Sum("discount"),
            total_subtotal=Sum("subtotal"),
        )

        return Response({
            "sales_count": sales.count(),
            "total_subtotal": summary["total_subtotal"] or 0,
            "total_discount": summary["total_discount"] or 0,
            "total_sales": summary["total_sales"] or 0,
        })

class MedicineSaleReturnAPIView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsPharmacyStaff]

    def post(self, request, sale_id):

        hospital_id = request.headers.get("X-Hospital-ID")

        if not hospital_id:
            return Response(
                {"error": "X-Hospital-ID header is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            from apps.hospitals.models import Hospital
            hospital = Hospital.objects.get(id=hospital_id)
        except Hospital.DoesNotExist:
            return Response(
                {"error": "Hospital not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not request.user.is_superuser:
            employee = getattr(request, "active_employee", None)

            if not employee or employee.hospital_id != hospital.id:
                return Response(
                    {"error": "You cannot access this hospital."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        try:
            sale_return = return_medicine_sale(
                sale_id=sale_id,
                hospital=hospital,
                items=request.data.get("items", []),
                reason=request.data.get("reason", ""),
            )
        except ValidationError as exc:
            return Response(
                {"error": exc.detail},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            MedicineSaleReturnSerializer(sale_return).data,
            status=status.HTTP_201_CREATED,
        )
