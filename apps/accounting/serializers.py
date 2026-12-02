from decimal import Decimal
from rest_framework import serializers

from apps.accounting.models import Invoice, InvoiceItem, Payment, PaymentMethod


class InvoiceItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceItem
        fields = [
            "id",
            "hospital_id",
            "department_id",
            "consultation_id",
            "test_order_item_id",
            "medicine_sale_item_id",
            "description",
            "quantity",
            "unit_price",
            "line_total",
            "status",
        ]
        read_only_fields = fields


class PaymentSerializer(serializers.ModelSerializer):
    invoice_id = serializers.UUIDField(read_only=True)
    account_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = Payment
        fields = [
            "id",
            "hospital_id",
            "invoice_id",
            "account_id",
            "received_by_hospital_user_id",
            "amount",
            "method",
            "kind",
            "status",
            "reference_no",
            "idempotency_key",
            "paid_at",
        ]
        read_only_fields = fields


class InvoiceSerializer(serializers.ModelSerializer):
    outstanding_balance = serializers.SerializerMethodField()
    items = InvoiceItemSerializer(many=True, read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)

    class Meta:
        model = Invoice
        fields = [
            "id",
            "hospital_id",
            "patient_id",
            "patient_visit_id",
            "created_by_hospital_user_id",
            "invoice_number",
            "subtotal",
            "discount",
            "total",
            "amount_paid",
            "outstanding_balance",
            "status",
            "issued_at",
            "items",
            "payments",
        ]
        read_only_fields = fields

    def get_outstanding_balance(self, obj: Invoice) -> str:
        outstanding = max(Decimal("0.00"), obj.total - obj.amount_paid)
        return f"{outstanding:.2f}"


class RecordPaymentInputSerializer(serializers.Serializer):
    account_id = serializers.UUIDField(required=True)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=True)
    method = serializers.ChoiceField(choices=PaymentMethod.choices, required=True)
    idempotency_key = serializers.CharField(max_length=160, required=True, allow_blank=False)
    income_category_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    reference_no = serializers.CharField(required=False, allow_blank=True, default="")
    description = serializers.CharField(required=False, allow_blank=True, default="")


class CreateVisitInvoiceInputSerializer(serializers.Serializer):
    patient_visit_id = serializers.UUIDField(required=True)
    discount = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, default=Decimal("0.00")
    )
    allow_multiple = serializers.BooleanField(required=False, default=False)


class ConsultationChargeInputSerializer(serializers.Serializer):
    consultation_id = serializers.UUIDField(required=True)
    department_id = serializers.UUIDField(required=True)


class DiagnosticChargeInputSerializer(serializers.Serializer):
    test_order_id = serializers.UUIDField(required=True)
    department_id = serializers.UUIDField(required=True)


class PharmacyChargeInputSerializer(serializers.Serializer):
    medicine_sale_id = serializers.UUIDField(required=True)
    department_id = serializers.UUIDField(required=True)
