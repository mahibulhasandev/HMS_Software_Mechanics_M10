from decimal import Decimal

from django.db import transaction
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounting.models import Account, Invoice, InvoiceStatus, Payment
from apps.accounting.permissions import IsAccountingStaff
from apps.accounting.rls import accounting_rls_context
from apps.accounting.serializers import (
    ConsultationChargeInputSerializer,
    CreateVisitInvoiceInputSerializer,
    DiagnosticChargeInputSerializer,
    InvoiceItemSerializer,
    InvoiceSerializer,
    PaymentSerializer,
    PharmacyChargeInputSerializer,
    RecordPaymentInputSerializer,
)
from apps.accounting.services import (
    create_visit_invoice,
    issue_invoice,
    post_consultation_to_invoice,
    post_medicine_sale_to_invoice,
    post_test_order_to_invoice,
    record_invoice_payment,
)
from apps.clinic.models import Consultation
from apps.core.models import Department
from apps.diagnostic.models import TestOrder
from apps.pharmacy.models import MedicineSale


class BaseAccountingAPIView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsAccountingStaff]


class AccountListView(BaseAccountingAPIView):
    """GET /api/accounting/accounts/"""

    def get(self, request):
        hospital_id = request.hospital_id
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                accounts = list(
                    Account.objects.filter(hospital_id=hospital_id, is_active=True)
                    .order_by("name")
                    .values("id", "name", "account_type", "account_number", "is_active")
                )
        return Response(
            [
                {
                    "id": str(a["id"]),
                    "name": a["name"],
                    "account_type": a["account_type"],
                    "account_number": a["account_number"],
                    "is_active": a["is_active"],
                }
                for a in accounts
            ],
            status=status.HTTP_200_OK,
        )


class InvoiceListView(BaseAccountingAPIView):
    """
    GET  /api/accounting/invoices/
    POST /api/accounting/invoices/
    """

    def get(self, request):
        hospital_id = request.hospital_id
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                qs = (
                    Invoice.objects.filter(hospital_id=hospital_id)
                    .prefetch_related("items", "payments")
                    .order_by("-issued_at")
                )
                status_filter = request.query_params.get("status")
                if status_filter:
                    qs = qs.filter(status=status_filter)
                visit_filter = request.query_params.get("patient_visit_id")
                if visit_filter:
                    qs = qs.filter(patient_visit_id=visit_filter)
                data = InvoiceSerializer(list(qs), many=True).data
        return Response(data, status=status.HTTP_200_OK)

    def post(self, request):
        hospital_id = request.hospital_id
        serializer = CreateVisitInvoiceInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data

        creator_id = (
            request.active_employee.id
            if getattr(request, "active_employee", None)
            else request.user.id
        )
        invoice = create_visit_invoice(
            hospital_id=hospital_id,
            patient_visit_id=v["patient_visit_id"],
            created_by_hospital_user_id=creator_id,
            discount=v["discount"],
            allow_multiple=v["allow_multiple"],
        )
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                hydrated = (
                    Invoice.objects.filter(id=invoice.id, hospital_id=hospital_id)
                    .prefetch_related("items", "payments")
                    .get()
                )
                data = InvoiceSerializer(hydrated).data
        return Response(data, status=status.HTTP_201_CREATED)


class InvoiceDetailView(BaseAccountingAPIView):
    """GET /api/accounting/invoices/<uuid:invoice_id>/"""

    def get(self, request, invoice_id):
        hospital_id = request.hospital_id
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                invoice = (
                    Invoice.objects.filter(id=invoice_id, hospital_id=hospital_id)
                    .prefetch_related("items", "payments")
                    .first()
                )
                if not invoice:
                    raise NotFound("Invoice not found in this hospital.")
                data = InvoiceSerializer(invoice).data
        return Response(data, status=status.HTTP_200_OK)


class VisitInvoiceListView(BaseAccountingAPIView):
    """GET /api/accounting/visits/<uuid:patient_visit_id>/invoices/"""

    def get(self, request, patient_visit_id):
        hospital_id = request.hospital_id
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                invoices = list(
                    Invoice.objects.filter(
                        hospital_id=hospital_id,
                        patient_visit_id=patient_visit_id,
                    )
                    .prefetch_related("items", "payments")
                    .order_by("issued_at", "id")
                )
                non_voided = [inv for inv in invoices if inv.status != InvoiceStatus.VOIDED]
                has_active_invoices = len(non_voided) > 0
                all_active_paid = has_active_invoices and all(
                    inv.status == InvoiceStatus.PAID for inv in non_voided
                )
                total_billed = sum((inv.total for inv in non_voided), Decimal("0.00"))
                total_paid = sum((inv.amount_paid for inv in non_voided), Decimal("0.00"))
                total_outstanding = max(Decimal("0.00"), total_billed - total_paid)
                serialized = InvoiceSerializer(invoices, many=True).data

        return Response(
            {
                "patient_visit_id": str(patient_visit_id),
                "has_active_invoices": has_active_invoices,
                "billing_settled": all_active_paid,
                "total_billed": f"{total_billed:.2f}",
                "total_paid": f"{total_paid:.2f}",
                "total_outstanding": f"{total_outstanding:.2f}",
                "invoices": serialized,
            },
            status=status.HTTP_200_OK,
        )


class InvoiceIssueView(BaseAccountingAPIView):
    """POST /api/accounting/invoices/<uuid:invoice_id>/issue/"""

    def post(self, request, invoice_id):
        hospital_id = request.hospital_id
        invoice = issue_invoice(invoice_id=invoice_id, hospital_id=hospital_id)
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                hydrated = (
                    Invoice.objects.filter(id=invoice.id, hospital_id=hospital_id)
                    .prefetch_related("items", "payments")
                    .get()
                )
                data = InvoiceSerializer(hydrated).data
        return Response(data, status=status.HTTP_200_OK)


class InvoicePaymentListCreateView(BaseAccountingAPIView):
    """
    GET  /api/accounting/invoices/<uuid:invoice_id>/payments/
    POST /api/accounting/invoices/<uuid:invoice_id>/payments/
    """

    def get(self, request, invoice_id):
        hospital_id = request.hospital_id
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                exists = Invoice.objects.filter(id=invoice_id, hospital_id=hospital_id).exists()
                if not exists:
                    raise NotFound("Invoice not found in this hospital.")
                payments = list(
                    Payment.objects.filter(hospital_id=hospital_id, invoice_id=invoice_id).order_by("paid_at", "id")
                )
                data = PaymentSerializer(payments, many=True).data
        return Response(data, status=status.HTTP_200_OK)

    def post(self, request, invoice_id):
        hospital_id = request.hospital_id
        serializer = RecordPaymentInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data

        receiver_id = request.active_employee.id if getattr(request, "active_employee", None) else request.user.id
        payment, created = record_invoice_payment(
            hospital_id=hospital_id,
            invoice_id=invoice_id,
            account_id=v["account_id"],
            amount=v["amount"],
            method=v["method"],
            received_by_hospital_user_id=receiver_id,
            idempotency_key=v["idempotency_key"],
            income_category_id=v.get("income_category_id"),
            reference_no=v.get("reference_no", ""),
            description=v.get("description", ""),
        )

        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                hydrated_inv = (
                    Invoice.objects.filter(id=invoice_id, hospital_id=hospital_id)
                    .prefetch_related("items", "payments")
                    .get()
                )
                payment_data = PaymentSerializer(payment).data
                invoice_data = InvoiceSerializer(hydrated_inv).data

        return Response(
            {
                "created": created,
                "payment": payment_data,
                "invoice": invoice_data,
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class InvoiceSettlementStatusView(BaseAccountingAPIView):
    """GET /api/accounting/invoices/<uuid:invoice_id>/settlement-status/"""

    def get(self, request, invoice_id):
        hospital_id = request.hospital_id
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                invoice = Invoice.objects.filter(id=invoice_id, hospital_id=hospital_id).first()
                if not invoice:
                    raise NotFound("Invoice not found in this hospital.")
                outstanding = max(Decimal("0.00"), invoice.total - invoice.amount_paid)
                data = {
                    "invoice_id": str(invoice.id),
                    "invoice_number": invoice.invoice_number,
                    "status": invoice.status,
                    "total": f"{invoice.total:.2f}",
                    "amount_paid": f"{invoice.amount_paid:.2f}",
                    "outstanding_balance": f"{outstanding:.2f}",
                    "is_settled": invoice.status == InvoiceStatus.PAID,
                }
        return Response(data, status=status.HTTP_200_OK)


class InvoiceConsultationChargeView(BaseAccountingAPIView):
    """POST /api/accounting/invoices/<uuid:invoice_id>/charges/consultation/"""

    def post(self, request, invoice_id):
        hospital_id = request.hospital_id
        serializer = ConsultationChargeInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data

        if not Department.objects.filter(id=v["department_id"], hospital_id=hospital_id).exists():
            raise ValidationError({"department_id": "Department was not found in this hospital."})
        if not Consultation.objects.filter(id=v["consultation_id"], hospital_id=hospital_id).exists():
            raise ValidationError({"consultation_id": "Consultation was not found in this hospital."})

        item = post_consultation_to_invoice(
            consultation_id=v["consultation_id"],
            invoice_id=invoice_id,
            department_id=v["department_id"],
        )
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                hydrated_inv = (
                    Invoice.objects.filter(id=invoice_id, hospital_id=hospital_id)
                    .prefetch_related("items", "payments")
                    .get()
                )
                item_data = InvoiceItemSerializer(item).data
                invoice_data = InvoiceSerializer(hydrated_inv).data

        return Response(
            {"item": item_data, "invoice": invoice_data},
            status=status.HTTP_201_CREATED,
        )


class InvoiceDiagnosticChargeView(BaseAccountingAPIView):
    """POST /api/accounting/invoices/<uuid:invoice_id>/charges/diagnostic/"""

    def post(self, request, invoice_id):
        hospital_id = request.hospital_id
        serializer = DiagnosticChargeInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data

        if not Department.objects.filter(id=v["department_id"], hospital_id=hospital_id).exists():
            raise ValidationError({"department_id": "Department was not found in this hospital."})
        test_order = TestOrder.objects.filter(
            id=v["test_order_id"], hospital_id=hospital_id
        ).first()
        if not test_order:
            raise ValidationError({"test_order_id": "TestOrder was not found in this hospital."})

        invoice, created_items = post_test_order_to_invoice(
            test_order=test_order,
            invoice_id=invoice_id,
            department_id=v["department_id"],
        )
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                hydrated_inv = (
                    Invoice.objects.filter(id=invoice.id, hospital_id=hospital_id)
                    .prefetch_related("items", "payments")
                    .get()
                )
                items_data = InvoiceItemSerializer(created_items, many=True).data
                invoice_data = InvoiceSerializer(hydrated_inv).data

        return Response(
            {"items": items_data, "invoice": invoice_data},
            status=status.HTTP_201_CREATED if created_items else status.HTTP_200_OK,
        )


class InvoicePharmacyChargeView(BaseAccountingAPIView):
    """POST /api/accounting/invoices/<uuid:invoice_id>/charges/pharmacy/"""

    def post(self, request, invoice_id):
        hospital_id = request.hospital_id
        serializer = PharmacyChargeInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data

        if not Department.objects.filter(id=v["department_id"], hospital_id=hospital_id).exists():
            raise ValidationError({"department_id": "Department was not found in this hospital."})
        if not MedicineSale.objects.filter(
            id=v["medicine_sale_id"], hospital_id=hospital_id
        ).exists():
            raise ValidationError({"medicine_sale_id": "MedicineSale was not found in this hospital."})

        invoice, created_items = post_medicine_sale_to_invoice(
            medicine_sale_id=v["medicine_sale_id"],
            invoice_id=invoice_id,
            department_id=v["department_id"],
        )
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                hydrated_inv = (
                    Invoice.objects.filter(id=invoice.id, hospital_id=hospital_id)
                    .prefetch_related("items", "payments")
                    .get()
                )
                items_data = InvoiceItemSerializer(created_items, many=True).data
                invoice_data = InvoiceSerializer(hydrated_inv).data

        return Response(
            {"items": items_data, "invoice": invoice_data},
            status=status.HTTP_201_CREATED if created_items else status.HTTP_200_OK,
        )
