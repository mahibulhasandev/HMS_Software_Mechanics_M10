from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Invoice, InvoiceStatus
from .ledger_permissions import AccountingRolePermission
from .patient_billing import validate_patient_reference


class InvoiceCreateSerializer(serializers.Serializer):
    invoice_number = serializers.CharField(
        max_length=100,
        allow_blank=False,
        trim_whitespace=True,
    )

    patient_id = serializers.UUIDField(required=False, allow_null=True)
    patient_visit_id = serializers.UUIDField(required=False, allow_null=True)

    def validate_invoice_number(self, value):
        hospital_id = self.context.get("hospital_id")
        if hospital_id is not None and Invoice.objects.filter(
            hospital_id=hospital_id,
            invoice_number=value,
        ).exists():
            raise serializers.ValidationError(
                "An invoice with this number already exists for this hospital."
            )
        return value

    def validate(self, attrs):
        unexpected = set(self.initial_data) - set(self.fields)

        if unexpected:
            raise serializers.ValidationError({
                "unexpected_fields": sorted(unexpected)
            })

        validate_patient_reference(
            attrs.get("patient_id"), attrs.get("patient_visit_id")
        )
        return attrs


class InvoiceListAPIView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [
        IsAuthenticated,
        AccountingRolePermission,
    ]

    def get(self, request):
        hospital_id = request.accounting_hospital_id

        invoices = list(
            Invoice.objects.filter(
                hospital_id=hospital_id
            )
            .order_by("-issued_at", "-id")
            .values(
                "id",
                "invoice_number",
                "patient_id",
                "patient_visit_id",
                "subtotal",
                "discount",
                "total",
                "amount_paid",
                "status",
                "issued_at",
            )[:100]
        )

        return Response({
            "hospital_id": str(hospital_id),
            "invoices": invoices,
        })

    def post(self, request):
        serializer = InvoiceCreateSerializer(
            data=request.data,
            context={"hospital_id": request.accounting_hospital_id},
        )
        serializer.is_valid(raise_exception=True)

        actor_uuid = getattr(
            request, "accounting_actor_uuid", None
        )

        if actor_uuid is None:
            raise PermissionDenied(
                "Accounting creator identity is unavailable."
            )

        try:
            # The database constraint remains the final concurrency guard.
            # This savepoint lets us convert a racing duplicate insert into
            # a normal validation response without breaking the outer request
            # transaction managed by AccountingHospitalContextMiddleware.
            with transaction.atomic():
                invoice = Invoice.objects.create(
                    hospital_id=request.accounting_hospital_id,
                    created_by_hospital_user_id=actor_uuid,
                    patient_id=serializer.validated_data.get("patient_id"),
                    patient_visit_id=serializer.validated_data.get("patient_visit_id"),
                    invoice_number=serializer.validated_data[
                        "invoice_number"
                    ],
                    subtotal=Decimal("0.00"),
                    discount=Decimal("0.00"),
                    total=Decimal("0.00"),
                    amount_paid=Decimal("0.00"),
                    status=InvoiceStatus.DRAFT,
                    issued_at=timezone.now(),
                )
        except IntegrityError as exc:
            cause = exc.__cause__
            constraint_name = getattr(
                getattr(cause, "diag", None),
                "constraint_name",
                None,
            )
            if constraint_name == "uq_invoice_hospital_number":
                raise serializers.ValidationError({
                    "invoice_number": (
                        "An invoice with this number already exists "
                        "for this hospital."
                    )
                }) from exc
            raise

        return Response(
            {
                "hospital_id": str(
                    request.accounting_hospital_id
                ),
                "invoice": {
                    "id": str(invoice.pk),
                    "invoice_number": invoice.invoice_number,
                    "patient_id": str(invoice.patient_id) if invoice.patient_id else None,
                    "patient_visit_id": str(invoice.patient_visit_id) if invoice.patient_visit_id else None,
                    "status": invoice.status,
                    "total": str(invoice.total),
                },
            },
            status=status.HTTP_201_CREATED,
        )
