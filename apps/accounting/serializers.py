from decimal import Decimal
from rest_framework import serializers

from apps.accounting.models import (
    Account,
    AccountType,
    Expense,
    ExpenseCategory,
    ExpenseStatus,
    IncomeCategory,
    Invoice,
    InvoiceItem,
    Payment,
    PaymentMethod,
    Transaction,
)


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
    refunded_payment_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = Payment
        fields = [
            "id",
            "hospital_id",
            "invoice_id",
            "account_id",
            "refunded_payment_id",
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
            "void_reason",
            "voided_by_hospital_user_id",
            "voided_at",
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


class AccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = Account
        fields = [
            "id",
            "hospital_id",
            "name",
            "account_type",
            "account_number",
            "opening_balance",
            "is_active",
        ]
        read_only_fields = ["id", "hospital_id"]

    def validate_name(self, value):
        trimmed = (value or "").strip()
        if not trimmed:
            raise serializers.ValidationError("Account name is required.")
        return trimmed

    def validate_account_number(self, value):
        trimmed = (value or "").strip()
        if not trimmed:
            raise serializers.ValidationError("Account number is required.")
        return trimmed

    def validate_opening_balance(self, value):
        if value < Decimal("0.00"):
            raise serializers.ValidationError("Opening balance cannot be negative.")
        return value


class AccountCreateInputSerializer(serializers.Serializer):
    name = serializers.CharField(required=True, allow_blank=False)
    account_type = serializers.ChoiceField(choices=AccountType.choices, required=True)
    account_number = serializers.CharField(required=True, allow_blank=False)
    opening_balance = serializers.DecimalField(
        max_digits=14, decimal_places=2, required=False, default=Decimal("0.00")
    )
    is_active = serializers.BooleanField(required=False, default=True)

    def validate_name(self, value):
        trimmed = value.strip()
        if not trimmed:
            raise serializers.ValidationError("Account name is required.")
        return trimmed

    def validate_account_number(self, value):
        trimmed = value.strip()
        if not trimmed:
            raise serializers.ValidationError("Account number is required.")
        return trimmed

    def validate_opening_balance(self, value):
        if value < Decimal("0.00"):
            raise serializers.ValidationError("Opening balance cannot be negative.")
        return value


class AccountUpdateInputSerializer(serializers.Serializer):
    name = serializers.CharField(required=False, allow_blank=False)
    account_type = serializers.ChoiceField(choices=AccountType.choices, required=False)
    account_number = serializers.CharField(required=False, allow_blank=False)
    opening_balance = serializers.DecimalField(max_digits=14, decimal_places=2, required=False)
    is_active = serializers.BooleanField(required=False)

    def validate_name(self, value):
        trimmed = value.strip()
        if not trimmed:
            raise serializers.ValidationError("Account name cannot be blank.")
        return trimmed

    def validate_account_number(self, value):
        trimmed = value.strip()
        if not trimmed:
            raise serializers.ValidationError("Account number cannot be blank.")
        return trimmed

    def validate_opening_balance(self, value):
        if value < Decimal("0.00"):
            raise serializers.ValidationError("Opening balance cannot be negative.")
        return value


class IncomeCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = IncomeCategory
        fields = ["id", "hospital_id", "department_id", "name"]
        read_only_fields = ["id", "hospital_id"]


class IncomeCategoryInputSerializer(serializers.Serializer):
    name = serializers.CharField(required=True, allow_blank=False)
    department_id = serializers.UUIDField(required=False, allow_null=True, default=None)

    def validate_name(self, value):
        trimmed = value.strip()
        if not trimmed:
            raise serializers.ValidationError("Income category name is required.")
        return trimmed


class ExpenseCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ExpenseCategory
        fields = ["id", "hospital_id", "name"]
        read_only_fields = ["id", "hospital_id"]


class ExpenseCategoryInputSerializer(serializers.Serializer):
    name = serializers.CharField(required=True, allow_blank=False)

    def validate_name(self, value):
        trimmed = value.strip()
        if not trimmed:
            raise serializers.ValidationError("Expense category name is required.")
        return trimmed


class ExpenseSerializer(serializers.ModelSerializer):
    expense_category_id = serializers.UUIDField(read_only=True)
    expense_category_name = serializers.CharField(source="expense_category.name", read_only=True)
    account_id = serializers.UUIDField(read_only=True)
    account_name = serializers.CharField(source="account.name", read_only=True)
    has_ledger_transaction = serializers.SerializerMethodField()

    class Meta:
        model = Expense
        fields = [
            "id",
            "hospital_id",
            "expense_category_id",
            "expense_category_name",
            "account_id",
            "account_name",
            "supplier_id",
            "approved_by_hospital_user_id",
            "amount",
            "expense_date",
            "description",
            "status",
            "has_ledger_transaction",
        ]
        read_only_fields = fields

    def get_has_ledger_transaction(self, obj: Expense) -> bool:
        return hasattr(obj, "ledger_transaction") and obj.ledger_transaction is not None


class ExpenseCreateInputSerializer(serializers.Serializer):
    expense_category_id = serializers.UUIDField(required=True)
    account_id = serializers.UUIDField(required=True)
    supplier_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=True)
    expense_date = serializers.DateField(required=True)
    description = serializers.CharField(required=True, allow_blank=False)
    status = serializers.ChoiceField(
        choices=[ExpenseStatus.DRAFT, ExpenseStatus.PENDING_APPROVAL],
        required=False,
        default=ExpenseStatus.DRAFT,
    )


class ExpenseUpdateInputSerializer(serializers.Serializer):
    expense_category_id = serializers.UUIDField(required=False)
    account_id = serializers.UUIDField(required=False)
    supplier_id = serializers.UUIDField(required=False, allow_null=True)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False)
    expense_date = serializers.DateField(required=False)
    description = serializers.CharField(required=False, allow_blank=False)


class ExpenseStatusInputSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[
            ExpenseStatus.PENDING_APPROVAL,
            ExpenseStatus.APPROVED,
            ExpenseStatus.PAID,
            ExpenseStatus.REJECTED,
        ],
        required=True,
    )


class TransactionSerializer(serializers.ModelSerializer):
    account_id = serializers.UUIDField(read_only=True)
    account_name = serializers.CharField(source="account.name", read_only=True)
    income_category_id = serializers.UUIDField(read_only=True, allow_null=True)
    income_category_name = serializers.SerializerMethodField()
    expense_category_id = serializers.UUIDField(read_only=True, allow_null=True)
    expense_category_name = serializers.SerializerMethodField()
    payment_id = serializers.UUIDField(read_only=True, allow_null=True)
    invoice_id = serializers.SerializerMethodField()
    invoice_number = serializers.SerializerMethodField()
    expense_id = serializers.UUIDField(read_only=True, allow_null=True)
    reversed_transaction_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = Transaction
        fields = [
            "id",
            "hospital_id",
            "account_id",
            "account_name",
            "income_category_id",
            "income_category_name",
            "expense_category_id",
            "expense_category_name",
            "payment_id",
            "invoice_id",
            "invoice_number",
            "expense_id",
            "reversed_transaction_id",
            "transaction_type",
            "amount",
            "transaction_date",
            "description",
        ]
        read_only_fields = fields

    def get_income_category_name(self, obj: Transaction):
        return obj.income_category.name if obj.income_category_id and obj.income_category else None

    def get_expense_category_name(self, obj: Transaction):
        return obj.expense_category.name if obj.expense_category_id and obj.expense_category else None

    def get_invoice_id(self, obj: Transaction):
        if obj.payment_id and obj.payment and obj.payment.invoice_id:
            return str(obj.payment.invoice_id)
        return None

    def get_invoice_number(self, obj: Transaction):
        if obj.payment_id and obj.payment and obj.payment.invoice_id and obj.payment.invoice:
            return obj.payment.invoice.invoice_number
        return None


class RecordRefundInputSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=True)
    idempotency_key = serializers.CharField(max_length=160, required=True, allow_blank=False)
    method = serializers.ChoiceField(choices=PaymentMethod.choices, required=False, allow_null=True, default=None)
    reference_no = serializers.CharField(required=False, allow_blank=True, default="")
    description = serializers.CharField(required=False, allow_blank=True, default="")


class VoidInvoiceInputSerializer(serializers.Serializer):
    void_reason = serializers.CharField(required=True, allow_blank=False)

    def validate_void_reason(self, value):
        trimmed = value.strip()
        if not trimmed:
            raise serializers.ValidationError("A void reason is required.")
        return trimmed
