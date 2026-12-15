from decimal import Decimal
import uuid

from django.db import transaction
from django.db.models import Count, DecimalField, F, Q, Sum
from django.db.models.functions import Coalesce, TruncDay, TruncMonth, TruncYear
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounting.models import (
    Account,
    Expense,
    ExpenseCategory,
    IncomeCategory,
    Invoice,
    InvoiceStatus,
    Payment,
    PaymentKind,
    Transaction,
    TransactionType,
)
from apps.accounting.permissions import IsAccountingStaff
from apps.accounting.rls import accounting_rls_context
from apps.accounting.serializers import (
    AccountCreateInputSerializer,
    AccountSerializer,
    AccountUpdateInputSerializer,
    ConsultationChargeInputSerializer,
    CreateVisitInvoiceInputSerializer,
    DiagnosticChargeInputSerializer,
    ExpenseCategoryInputSerializer,
    ExpenseCategorySerializer,
    ExpenseCreateInputSerializer,
    ExpenseSerializer,
    ExpenseStatusInputSerializer,
    ExpenseUpdateInputSerializer,
    IncomeCategoryInputSerializer,
    IncomeCategorySerializer,
    InvoiceItemSerializer,
    InvoiceSerializer,
    PaymentSerializer,
    PharmacyChargeInputSerializer,
    RecordPaymentInputSerializer,
    RecordRefundInputSerializer,
    TransactionSerializer,
    VoidInvoiceInputSerializer,
)
from apps.accounting.services import (
    create_expense,
    create_visit_invoice,
    issue_invoice,
    post_consultation_to_invoice,
    post_medicine_sale_to_invoice,
    post_test_order_to_invoice,
    record_invoice_payment,
    record_payment_refund,
    transition_expense_status,
    update_expense,
    void_invoice,
)
from apps.clinic.models import Consultation
from apps.core.models import Department
from apps.diagnostic.models import TestOrder
from apps.pharmacy.models import MedicineSale


class BaseAccountingAPIView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsAccountingStaff]


class AccountListView(BaseAccountingAPIView):
    """
    GET  /api/accounting/accounts/
    POST /api/accounting/accounts/
    """

    def get(self, request):
        hospital_id = request.hospital_id
        include_inactive = str(request.query_params.get("include_inactive", "")).lower() in ("1", "true", "yes")
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                qs = Account.objects.filter(hospital_id=hospital_id)
                if not include_inactive:
                    qs = qs.filter(is_active=True)
                accounts = list(
                    qs.order_by("name").values(
                        "id", "name", "account_type", "account_number", "opening_balance", "is_active"
                    )
                )
        return Response(
            [
                {
                    "id": str(a["id"]),
                    "name": a["name"],
                    "account_type": a["account_type"],
                    "account_number": a["account_number"],
                    "opening_balance": f"{a['opening_balance']:.2f}",
                    "is_active": a["is_active"],
                }
                for a in accounts
            ],
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        hospital_id = request.hospital_id
        serializer = AccountCreateInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data

        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                if Account.objects.filter(
                    hospital_id=hospital_id,
                    account_number__iexact=v["account_number"],
                ).exists():
                    raise ValidationError({"account_number": "An account with this number already exists in this hospital."})
                account = Account.objects.create(
                    hospital_id=hospital_id,
                    name=v["name"],
                    account_type=v["account_type"],
                    account_number=v["account_number"],
                    opening_balance=v["opening_balance"],
                    is_active=v["is_active"],
                )
                data = AccountSerializer(account).data
        return Response(data, status=status.HTTP_201_CREATED)


class AccountDetailView(BaseAccountingAPIView):
    """
    GET   /api/accounting/accounts/<uuid:account_id>/
    PATCH /api/accounting/accounts/<uuid:account_id>/
    """

    def get(self, request, account_id):
        hospital_id = request.hospital_id
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                account = Account.objects.filter(id=account_id, hospital_id=hospital_id).first()
                if not account:
                    raise NotFound("Account not found in this hospital.")
                data = AccountSerializer(account).data
        return Response(data, status=status.HTTP_200_OK)

    def patch(self, request, account_id):
        hospital_id = request.hospital_id
        serializer = AccountUpdateInputSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data

        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                account = Account.objects.select_for_update().filter(id=account_id, hospital_id=hospital_id).first()
                if not account:
                    raise NotFound("Account not found in this hospital.")
                if "account_number" in v:
                    dup = Account.objects.filter(
                        hospital_id=hospital_id,
                        account_number__iexact=v["account_number"],
                    ).exclude(id=account.id).exists()
                    if dup:
                        raise ValidationError({"account_number": "An account with this number already exists in this hospital."})
                for field in ("name", "account_type", "account_number", "opening_balance", "is_active"):
                    if field in v:
                        setattr(account, field, v[field])
                account.save()
                data = AccountSerializer(account).data
        return Response(data, status=status.HTTP_200_OK)


class IncomeCategoryListCreateView(BaseAccountingAPIView):
    """
    GET  /api/accounting/income-categories/
    POST /api/accounting/income-categories/
    """

    def get(self, request):
        hospital_id = request.hospital_id
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                categories = list(
                    IncomeCategory.objects.filter(hospital_id=hospital_id).order_by("name")
                )
                data = IncomeCategorySerializer(categories, many=True).data
        return Response(data, status=status.HTTP_200_OK)

    def post(self, request):
        hospital_id = request.hospital_id
        serializer = IncomeCategoryInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data

        department_id = v.get("department_id")
        if department_id is not None:
            if not Department.objects.filter(id=department_id, hospital_id=hospital_id).exists():
                raise ValidationError({"department_id": "Department does not belong to this hospital."})

        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                if IncomeCategory.objects.filter(
                    hospital_id=hospital_id,
                    name__iexact=v["name"],
                ).exists():
                    raise ValidationError({"name": "An income category with this name already exists in this hospital."})
                category = IncomeCategory.objects.create(
                    hospital_id=hospital_id,
                    name=v["name"],
                    department_id=department_id,
                )
                data = IncomeCategorySerializer(category).data
        return Response(data, status=status.HTTP_201_CREATED)


class IncomeCategoryDetailView(BaseAccountingAPIView):
    """
    GET   /api/accounting/income-categories/<uuid:category_id>/
    PATCH /api/accounting/income-categories/<uuid:category_id>/
    """

    def get(self, request, category_id):
        hospital_id = request.hospital_id
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                category = IncomeCategory.objects.filter(id=category_id, hospital_id=hospital_id).first()
                if not category:
                    raise NotFound("Income category not found in this hospital.")
                data = IncomeCategorySerializer(category).data
        return Response(data, status=status.HTTP_200_OK)

    def patch(self, request, category_id):
        hospital_id = request.hospital_id
        serializer = IncomeCategoryInputSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data

        if "department_id" in v and v["department_id"] is not None:
            if not Department.objects.filter(id=v["department_id"], hospital_id=hospital_id).exists():
                raise ValidationError({"department_id": "Department does not belong to this hospital."})

        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                category = IncomeCategory.objects.select_for_update().filter(
                    id=category_id, hospital_id=hospital_id
                ).first()
                if not category:
                    raise NotFound("Income category not found in this hospital.")
                if "name" in v:
                    if IncomeCategory.objects.filter(
                        hospital_id=hospital_id,
                        name__iexact=v["name"],
                    ).exclude(id=category.id).exists():
                        raise ValidationError({"name": "An income category with this name already exists in this hospital."})
                    category.name = v["name"]
                if "department_id" in v:
                    category.department_id = v["department_id"]
                category.save()
                data = IncomeCategorySerializer(category).data
        return Response(data, status=status.HTTP_200_OK)


class ExpenseCategoryListCreateView(BaseAccountingAPIView):
    """
    GET  /api/accounting/expense-categories/
    POST /api/accounting/expense-categories/
    """

    def get(self, request):
        hospital_id = request.hospital_id
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                categories = list(
                    ExpenseCategory.objects.filter(hospital_id=hospital_id).order_by("name")
                )
                data = ExpenseCategorySerializer(categories, many=True).data
        return Response(data, status=status.HTTP_200_OK)

    def post(self, request):
        hospital_id = request.hospital_id
        serializer = ExpenseCategoryInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data

        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                if ExpenseCategory.objects.filter(
                    hospital_id=hospital_id,
                    name__iexact=v["name"],
                ).exists():
                    raise ValidationError({"name": "An expense category with this name already exists in this hospital."})
                category = ExpenseCategory.objects.create(
                    hospital_id=hospital_id,
                    name=v["name"],
                )
                data = ExpenseCategorySerializer(category).data
        return Response(data, status=status.HTTP_201_CREATED)


class ExpenseCategoryDetailView(BaseAccountingAPIView):
    """
    GET   /api/accounting/expense-categories/<uuid:category_id>/
    PATCH /api/accounting/expense-categories/<uuid:category_id>/
    """

    def get(self, request, category_id):
        hospital_id = request.hospital_id
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                category = ExpenseCategory.objects.filter(id=category_id, hospital_id=hospital_id).first()
                if not category:
                    raise NotFound("Expense category not found in this hospital.")
                data = ExpenseCategorySerializer(category).data
        return Response(data, status=status.HTTP_200_OK)

    def patch(self, request, category_id):
        hospital_id = request.hospital_id
        serializer = ExpenseCategoryInputSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data

        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                category = ExpenseCategory.objects.select_for_update().filter(
                    id=category_id, hospital_id=hospital_id
                ).first()
                if not category:
                    raise NotFound("Expense category not found in this hospital.")
                if "name" in v:
                    if ExpenseCategory.objects.filter(
                        hospital_id=hospital_id,
                        name__iexact=v["name"],
                    ).exclude(id=category.id).exists():
                        raise ValidationError({"name": "An expense category with this name already exists in this hospital."})
                    category.name = v["name"]
                category.save()
                data = ExpenseCategorySerializer(category).data
        return Response(data, status=status.HTTP_200_OK)


class ExpenseListCreateView(BaseAccountingAPIView):
    """
    GET  /api/accounting/expenses/
    POST /api/accounting/expenses/
    """

    def get(self, request):
        hospital_id = request.hospital_id
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                qs = (
                    Expense.objects.filter(hospital_id=hospital_id)
                    .select_related("expense_category", "account", "ledger_transaction")
                    .order_by("-expense_date", "-id")
                )
                status_filter = request.query_params.get("status")
                if status_filter:
                    qs = qs.filter(status=status_filter)
                cat_filter = request.query_params.get("expense_category_id")
                if cat_filter:
                    qs = qs.filter(expense_category_id=cat_filter)
                acct_filter = request.query_params.get("account_id")
                if acct_filter:
                    qs = qs.filter(account_id=acct_filter)
                date_from = request.query_params.get("date_from")
                if date_from:
                    qs = qs.filter(expense_date__gte=date_from)
                date_to = request.query_params.get("date_to")
                if date_to:
                    qs = qs.filter(expense_date__lte=date_to)
                data = ExpenseSerializer(list(qs), many=True).data
        return Response(data, status=status.HTTP_200_OK)

    def post(self, request):
        hospital_id = request.hospital_id
        serializer = ExpenseCreateInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data

        expense = create_expense(
            hospital_id=hospital_id,
            expense_category_id=v["expense_category_id"],
            account_id=v["account_id"],
            amount=v["amount"],
            expense_date=v["expense_date"],
            description=v["description"],
            supplier_id=v.get("supplier_id"),
            initial_status=v["status"],
        )
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                hydrated = (
                    Expense.objects.filter(id=expense.id, hospital_id=hospital_id)
                    .select_related("expense_category", "account", "ledger_transaction")
                    .get()
                )
                data = ExpenseSerializer(hydrated).data
        return Response(data, status=status.HTTP_201_CREATED)


class ExpenseDetailView(BaseAccountingAPIView):
    """
    GET   /api/accounting/expenses/<uuid:expense_id>/
    PATCH /api/accounting/expenses/<uuid:expense_id>/
    """

    def get(self, request, expense_id):
        hospital_id = request.hospital_id
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                expense = (
                    Expense.objects.filter(id=expense_id, hospital_id=hospital_id)
                    .select_related("expense_category", "account", "ledger_transaction")
                    .first()
                )
                if not expense:
                    raise NotFound("Expense not found in this hospital.")
                data = ExpenseSerializer(expense).data
        return Response(data, status=status.HTTP_200_OK)

    def patch(self, request, expense_id):
        hospital_id = request.hospital_id
        serializer = ExpenseUpdateInputSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data

        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                if not Expense.objects.filter(id=expense_id, hospital_id=hospital_id).exists():
                    raise NotFound("Expense not found in this hospital.")

        kwargs = {
            "hospital_id": hospital_id,
            "expense_id": expense_id,
            "expense_category_id": v.get("expense_category_id"),
            "account_id": v.get("account_id"),
            "amount": v.get("amount"),
            "expense_date": v.get("expense_date"),
            "description": v.get("description"),
        }
        if "supplier_id" in v:
            kwargs["supplier_id"] = v["supplier_id"]

        expense = update_expense(**kwargs)
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                hydrated = (
                    Expense.objects.filter(id=expense.id, hospital_id=hospital_id)
                    .select_related("expense_category", "account", "ledger_transaction")
                    .get()
                )
                data = ExpenseSerializer(hydrated).data
        return Response(data, status=status.HTTP_200_OK)


def _parse_uuid_param(raw_value: str, param_name: str) -> str:
    try:
        return str(uuid.UUID(str(raw_value)))
    except (ValueError, TypeError, AttributeError):
        raise ValidationError({param_name: f"Invalid UUID for '{param_name}'."})


class TransactionListView(BaseAccountingAPIView):
    """GET /api/accounting/transactions/ (strictly read-only, hospital-scoped, paginated)."""

    def get(self, request):
        hospital_id = request.hospital_id
        tx_type = (request.query_params.get("transaction_type") or "").strip()
        if tx_type and tx_type not in TransactionType.values:
            raise ValidationError({"transaction_type": f"Invalid transaction_type '{tx_type}'."})

        account_id = (request.query_params.get("account_id") or "").strip()
        if account_id:
            account_id = _parse_uuid_param(account_id, "account_id")

        expense_id = (request.query_params.get("expense_id") or "").strip()
        if expense_id:
            expense_id = _parse_uuid_param(expense_id, "expense_id")

        invoice_id = (request.query_params.get("invoice_id") or "").strip()
        if invoice_id:
            invoice_id = _parse_uuid_param(invoice_id, "invoice_id")

        raw_date_from = (request.query_params.get("date_from") or "").strip()
        date_from = None
        if raw_date_from:
            date_from = parse_date(raw_date_from)
            if date_from is None:
                raise ValidationError({"date_from": "Invalid date format. Use YYYY-MM-DD."})

        raw_date_to = (request.query_params.get("date_to") or "").strip()
        date_to = None
        if raw_date_to:
            date_to = parse_date(raw_date_to)
            if date_to is None:
                raise ValidationError({"date_to": "Invalid date format. Use YYYY-MM-DD."})

        if date_from and date_to and date_from > date_to:
            raise ValidationError({"date_from": "date_from cannot be after date_to."})

        try:
            page = int(request.query_params.get("page", 1))
            if page < 1:
                raise ValueError
        except (TypeError, ValueError):
            raise ValidationError({"page": "page must be a positive integer."})

        try:
            page_size = int(request.query_params.get("page_size", 25))
            if page_size < 1 or page_size > 100:
                raise ValueError
        except (TypeError, ValueError):
            raise ValidationError({"page_size": "page_size must be between 1 and 100."})

        search = (request.query_params.get("search") or request.query_params.get("q") or "").strip()

        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                qs = (
                    Transaction.objects.filter(hospital_id=hospital_id)
                    .select_related(
                        "account",
                        "income_category",
                        "expense_category",
                        "payment",
                        "payment__invoice",
                        "expense",
                        "reversed_transaction",
                    )
                    .order_by("-transaction_date", "-id")
                )
                if tx_type:
                    qs = qs.filter(transaction_type=tx_type)
                if account_id:
                    qs = qs.filter(account_id=account_id)
                if expense_id:
                    qs = qs.filter(expense_id=expense_id)
                if invoice_id:
                    qs = qs.filter(payment__invoice_id=invoice_id)
                if date_from:
                    qs = qs.filter(transaction_date__gte=date_from)
                if date_to:
                    qs = qs.filter(transaction_date__lte=date_to)
                if search:
                    qs = qs.filter(
                        Q(description__icontains=search)
                        | Q(account__name__icontains=search)
                        | Q(payment__invoice__invoice_number__icontains=search)
                        | Q(payment__reference_no__icontains=search)
                        | Q(expense__description__icontains=search)
                    )

                total_count = qs.count()
                offset = (page - 1) * page_size
                items = list(qs[offset : offset + page_size])
                serialized = TransactionSerializer(items, many=True).data

        return Response(
            {
                "count": total_count,
                "page": page,
                "page_size": page_size,
                "results": serialized,
            },
            status=status.HTTP_200_OK,
        )


class TransactionDetailView(BaseAccountingAPIView):
    """GET /api/accounting/transactions/<uuid:transaction_id>/ (strictly read-only)."""

    def get(self, request, transaction_id):
        hospital_id = request.hospital_id
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                tx = (
                    Transaction.objects.filter(id=transaction_id, hospital_id=hospital_id)
                    .select_related(
                        "account",
                        "income_category",
                        "expense_category",
                        "payment",
                        "payment__invoice",
                        "expense",
                        "reversed_transaction",
                    )
                    .first()
                )
                if not tx:
                    raise NotFound("Transaction not found in this hospital.")
                data = TransactionSerializer(tx).data
        return Response(data, status=status.HTTP_200_OK)


class ExpenseTransitionStatusView(BaseAccountingAPIView):
    """POST /api/accounting/expenses/<uuid:expense_id>/transition-status/"""

    def post(self, request, expense_id):
        hospital_id = request.hospital_id
        serializer = ExpenseStatusInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        target_status = serializer.validated_data["status"]

        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                if not Expense.objects.filter(id=expense_id, hospital_id=hospital_id).exists():
                    raise NotFound("Expense not found in this hospital.")

        actor_id = request.active_employee.id if getattr(request, "active_employee", None) else request.user.id
        expense = transition_expense_status(
            hospital_id=hospital_id,
            expense_id=expense_id,
            target_status=target_status,
            actor_hospital_user_id=actor_id,
        )
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                hydrated = (
                    Expense.objects.filter(id=expense.id, hospital_id=hospital_id)
                    .select_related("expense_category", "account", "ledger_transaction")
                    .get()
                )
                data = ExpenseSerializer(hydrated).data
        return Response(data, status=status.HTTP_200_OK)


def _parse_uuid_param(raw_value: str, param_name: str) -> str:
    try:
        return str(uuid.UUID(str(raw_value)))
    except (ValueError, TypeError, AttributeError):
        raise ValidationError({param_name: f"Invalid UUID for '{param_name}'."})


class TransactionListView(BaseAccountingAPIView):
    """GET /api/accounting/transactions/ (strictly read-only, hospital-scoped, paginated)."""

    def get(self, request):
        hospital_id = request.hospital_id
        tx_type = (request.query_params.get("transaction_type") or "").strip()
        if tx_type and tx_type not in TransactionType.values:
            raise ValidationError({"transaction_type": f"Invalid transaction_type '{tx_type}'."})

        account_id = (request.query_params.get("account_id") or "").strip()
        if account_id:
            account_id = _parse_uuid_param(account_id, "account_id")

        expense_id = (request.query_params.get("expense_id") or "").strip()
        if expense_id:
            expense_id = _parse_uuid_param(expense_id, "expense_id")

        invoice_id = (request.query_params.get("invoice_id") or "").strip()
        if invoice_id:
            invoice_id = _parse_uuid_param(invoice_id, "invoice_id")

        raw_date_from = (request.query_params.get("date_from") or "").strip()
        date_from = None
        if raw_date_from:
            date_from = parse_date(raw_date_from)
            if date_from is None:
                raise ValidationError({"date_from": "Invalid date format. Use YYYY-MM-DD."})

        raw_date_to = (request.query_params.get("date_to") or "").strip()
        date_to = None
        if raw_date_to:
            date_to = parse_date(raw_date_to)
            if date_to is None:
                raise ValidationError({"date_to": "Invalid date format. Use YYYY-MM-DD."})

        if date_from and date_to and date_from > date_to:
            raise ValidationError({"date_from": "date_from cannot be after date_to."})

        try:
            page = int(request.query_params.get("page", 1))
            if page < 1:
                raise ValueError
        except (TypeError, ValueError):
            raise ValidationError({"page": "page must be a positive integer."})

        try:
            page_size = int(request.query_params.get("page_size", 25))
            if page_size < 1 or page_size > 100:
                raise ValueError
        except (TypeError, ValueError):
            raise ValidationError({"page_size": "page_size must be between 1 and 100."})

        search = (request.query_params.get("search") or request.query_params.get("q") or "").strip()

        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                qs = (
                    Transaction.objects.filter(hospital_id=hospital_id)
                    .select_related(
                        "account",
                        "income_category",
                        "expense_category",
                        "payment",
                        "payment__invoice",
                        "expense",
                        "reversed_transaction",
                    )
                    .order_by("-transaction_date", "-id")
                )
                if tx_type:
                    qs = qs.filter(transaction_type=tx_type)
                if account_id:
                    qs = qs.filter(account_id=account_id)
                if expense_id:
                    qs = qs.filter(expense_id=expense_id)
                if invoice_id:
                    qs = qs.filter(payment__invoice_id=invoice_id)
                if date_from:
                    qs = qs.filter(transaction_date__gte=date_from)
                if date_to:
                    qs = qs.filter(transaction_date__lte=date_to)
                if search:
                    qs = qs.filter(
                        Q(description__icontains=search)
                        | Q(account__name__icontains=search)
                        | Q(payment__invoice__invoice_number__icontains=search)
                        | Q(payment__reference_no__icontains=search)
                        | Q(expense__description__icontains=search)
                    )

                total_count = qs.count()
                offset = (page - 1) * page_size
                items = list(qs[offset : offset + page_size])
                serialized = TransactionSerializer(items, many=True).data

        return Response(
            {
                "count": total_count,
                "page": page,
                "page_size": page_size,
                "results": serialized,
            },
            status=status.HTTP_200_OK,
        )


class TransactionDetailView(BaseAccountingAPIView):
    """GET /api/accounting/transactions/<uuid:transaction_id>/ (strictly read-only)."""

    def get(self, request, transaction_id):
        hospital_id = request.hospital_id
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                tx = (
                    Transaction.objects.filter(id=transaction_id, hospital_id=hospital_id)
                    .select_related(
                        "account",
                        "income_category",
                        "expense_category",
                        "payment",
                        "payment__invoice",
                        "expense",
                        "reversed_transaction",
                    )
                    .first()
                )
                if not tx:
                    raise NotFound("Transaction not found in this hospital.")
                data = TransactionSerializer(tx).data
        return Response(data, status=status.HTTP_200_OK)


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


def _parse_report_date_range(request, *, max_daily_days=None):
    raw_from = (request.query_params.get("date_from") or "").strip()
    raw_to = (request.query_params.get("date_to") or "").strip()
    date_from = None
    date_to = None
    if raw_from:
        date_from = parse_date(raw_from)
        if date_from is None:
            raise ValidationError({"date_from": "Invalid date format. Use YYYY-MM-DD."})
    if raw_to:
        date_to = parse_date(raw_to)
        if date_to is None:
            raise ValidationError({"date_to": "Invalid date format. Use YYYY-MM-DD."})
    if date_from and date_to and date_from > date_to:
        raise ValidationError({"date_from": "date_from cannot be after date_to."})
    if max_daily_days and date_from and date_to and (date_to - date_from).days > max_daily_days:
        raise ValidationError({"date_range": f"Daily periodic report cannot exceed {max_daily_days} days."})
    return date_from, date_to


def _money_str(value) -> str:
    return f"{(value if value is not None else Decimal('0.00')):.2f}"


class ReportOverviewView(BaseAccountingAPIView):
    """GET /api/accounting/reports/overview/"""

    def get(self, request):
        hospital_id = request.hospital_id
        date_from, date_to = _parse_report_date_range(request)

        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                tx_qs = Transaction.objects.filter(hospital_id=hospital_id)
                if date_from:
                    tx_qs = tx_qs.filter(transaction_date__gte=date_from)
                if date_to:
                    tx_qs = tx_qs.filter(transaction_date__lte=date_to)

                tx_agg = tx_qs.aggregate(
                    gross_income=Coalesce(
                        Sum("amount", filter=Q(transaction_type=TransactionType.INCOME)),
                        Decimal("0.00"),
                        output_field=DecimalField(max_digits=14, decimal_places=2),
                    ),
                    total_refunds=Coalesce(
                        Sum("amount", filter=Q(transaction_type=TransactionType.REFUND)),
                        Decimal("0.00"),
                        output_field=DecimalField(max_digits=14, decimal_places=2),
                    ),
                    total_expenses=Coalesce(
                        Sum("amount", filter=Q(transaction_type=TransactionType.EXPENSE)),
                        Decimal("0.00"),
                        output_field=DecimalField(max_digits=14, decimal_places=2),
                    ),
                    excluded_reversal_total=Coalesce(
                        Sum("amount", filter=Q(transaction_type=TransactionType.REVERSAL)),
                        Decimal("0.00"),
                        output_field=DecimalField(max_digits=14, decimal_places=2),
                    ),
                )
                gross_income = tx_agg["gross_income"]
                total_refunds = tx_agg["total_refunds"]
                net_income = gross_income - total_refunds
                total_expenses = tx_agg["total_expenses"]
                net_difference = net_income - total_expenses

                inv_qs = Invoice.objects.filter(hospital_id=hospital_id)
                if date_from:
                    inv_qs = inv_qs.filter(issued_at__date__gte=date_from)
                if date_to:
                    inv_qs = inv_qs.filter(issued_at__date__lte=date_to)

                active_statuses = [
                    InvoiceStatus.ISSUED,
                    InvoiceStatus.PARTIALLY_PAID,
                    InvoiceStatus.PAID,
                ]
                unpaid_active_statuses = [
                    InvoiceStatus.ISSUED,
                    InvoiceStatus.PARTIALLY_PAID,
                ]
                inv_agg = inv_qs.aggregate(
                    total_invoices=Count("id"),
                    draft_invoices=Count("id", filter=Q(status=InvoiceStatus.DRAFT)),
                    issued_invoices=Count("id", filter=Q(status=InvoiceStatus.ISSUED)),
                    partially_paid_invoices=Count("id", filter=Q(status=InvoiceStatus.PARTIALLY_PAID)),
                    paid_invoices=Count("id", filter=Q(status=InvoiceStatus.PAID)),
                    voided_invoices=Count("id", filter=Q(status=InvoiceStatus.VOIDED)),
                    billed_total=Coalesce(
                        Sum("total", filter=Q(status__in=active_statuses)),
                        Decimal("0.00"),
                        output_field=DecimalField(max_digits=14, decimal_places=2),
                    ),
                    invoice_amount_paid=Coalesce(
                        Sum("amount_paid", filter=Q(status__in=active_statuses)),
                        Decimal("0.00"),
                        output_field=DecimalField(max_digits=14, decimal_places=2),
                    ),
                    outstanding_invoice_balance=Coalesce(
                        Sum(F("total") - F("amount_paid"), filter=Q(status__in=unpaid_active_statuses)),
                        Decimal("0.00"),
                        output_field=DecimalField(max_digits=14, decimal_places=2),
                    ),
                )

        return Response(
            {
                "gross_income": _money_str(gross_income),
                "total_refunds": _money_str(total_refunds),
                "net_income": _money_str(net_income),
                "total_income": _money_str(net_income),
                "total_expenses": _money_str(total_expenses),
                "net_difference": _money_str(net_difference),
                "excluded_refund_total": _money_str(total_refunds),
                "excluded_reversal_total": _money_str(tx_agg["excluded_reversal_total"]),
                "refunds_and_reversals_excluded_from_net": False,
                "reversals_excluded_from_net": True,
                "total_invoices": inv_agg["total_invoices"],
                "draft_invoices": inv_agg["draft_invoices"],
                "issued_invoices": inv_agg["issued_invoices"],
                "partially_paid_invoices": inv_agg["partially_paid_invoices"],
                "paid_invoices": inv_agg["paid_invoices"],
                "voided_invoices": inv_agg["voided_invoices"],
                "billed_total": _money_str(inv_agg["billed_total"]),
                "invoice_amount_paid": _money_str(inv_agg["invoice_amount_paid"]),
                "outstanding_invoice_balance": _money_str(max(Decimal("0.00"), inv_agg["outstanding_invoice_balance"])),
            },
            status=status.HTTP_200_OK,
        )


class ReportIncomeView(BaseAccountingAPIView):
    """GET /api/accounting/reports/income/"""

    def get(self, request):
        hospital_id = request.hospital_id
        date_from, date_to = _parse_report_date_range(request)
        account_id = (request.query_params.get("account_id") or "").strip()
        if account_id:
            account_id = _parse_uuid_param(account_id, "account_id")
        category_id = (request.query_params.get("category_id") or "").strip()
        if category_id:
            category_id = _parse_uuid_param(category_id, "category_id")
        tx_type = (request.query_params.get("transaction_type") or "").strip()
        if tx_type and tx_type != TransactionType.INCOME:
            if tx_type not in TransactionType.values:
                raise ValidationError({"transaction_type": f"Invalid transaction_type '{tx_type}'."})

        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                qs = Transaction.objects.filter(
                    hospital_id=hospital_id,
                    transaction_type__in=[TransactionType.INCOME, TransactionType.REFUND],
                )
                if date_from:
                    qs = qs.filter(transaction_date__gte=date_from)
                if date_to:
                    qs = qs.filter(transaction_date__lte=date_to)
                if account_id:
                    qs = qs.filter(account_id=account_id)
                if category_id:
                    qs = qs.filter(income_category_id=category_id)
                if tx_type:
                    qs = qs.filter(transaction_type=tx_type)

                agg = qs.aggregate(
                    gross_income=Coalesce(
                        Sum("amount", filter=Q(transaction_type=TransactionType.INCOME)),
                        Decimal("0.00"),
                        output_field=DecimalField(max_digits=14, decimal_places=2),
                    ),
                    total_refunds=Coalesce(
                        Sum("amount", filter=Q(transaction_type=TransactionType.REFUND)),
                        Decimal("0.00"),
                        output_field=DecimalField(max_digits=14, decimal_places=2),
                    ),
                )
                gross_income = agg["gross_income"]
                total_refunds = agg["total_refunds"]
                net_income = gross_income - total_refunds

                by_account = []
                for row in (
                    qs.values("account_id", "account__name")
                    .annotate(
                        gross=Coalesce(Sum("amount", filter=Q(transaction_type=TransactionType.INCOME)), Decimal("0.00"), output_field=DecimalField(max_digits=14, decimal_places=2)),
                        refunds=Coalesce(Sum("amount", filter=Q(transaction_type=TransactionType.REFUND)), Decimal("0.00"), output_field=DecimalField(max_digits=14, decimal_places=2)),
                        count=Count("id"),
                    )
                    .order_by("-gross", "account__name")
                ):
                    by_account.append(
                        {
                            "account_id": str(row["account_id"]),
                            "account_name": row["account__name"],
                            "gross_total": _money_str(row["gross"]),
                            "refund_total": _money_str(row["refunds"]),
                            "total": _money_str(row["gross"] - row["refunds"]),
                            "count": row["count"],
                        }
                    )

                by_category = [
                    {
                        "category_id": str(row["income_category_id"]) if row["income_category_id"] else None,
                        "category_name": row["income_category__name"] or "Uncategorized",
                        "total": _money_str(row["total"]),
                        "count": row["count"],
                    }
                    for row in qs.filter(transaction_type=TransactionType.INCOME)
                    .values("income_category_id", "income_category__name")
                    .annotate(
                        total=Coalesce(Sum("amount"), Decimal("0.00"), output_field=DecimalField(max_digits=14, decimal_places=2)),
                        count=Count("id"),
                    )
                    .order_by("-total", "income_category__name")
                ]

                by_transaction_type = [
                    {
                        "transaction_type": row["transaction_type"],
                        "total": _money_str(row["total"]),
                        "count": row["count"],
                    }
                    for row in qs.values("transaction_type")
                    .annotate(
                        total=Coalesce(Sum("amount"), Decimal("0.00"), output_field=DecimalField(max_digits=14, decimal_places=2)),
                        count=Count("id"),
                    )
                    .order_by("transaction_type")
                ]

        return Response(
            {
                "gross_income": _money_str(gross_income),
                "total_refunds": _money_str(total_refunds),
                "net_income": _money_str(net_income),
                "total_income": _money_str(net_income),
                "by_transaction_type": by_transaction_type,
                "by_account": by_account,
                "by_category": by_category,
            },
            status=status.HTTP_200_OK,
        )


class ReportExpensesView(BaseAccountingAPIView):
    """GET /api/accounting/reports/expenses/"""

    def get(self, request):
        hospital_id = request.hospital_id
        date_from, date_to = _parse_report_date_range(request)
        account_id = (request.query_params.get("account_id") or "").strip()
        if account_id:
            account_id = _parse_uuid_param(account_id, "account_id")
        category_id = (request.query_params.get("category_id") or "").strip()
        if category_id:
            category_id = _parse_uuid_param(category_id, "category_id")

        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                tx_qs = Transaction.objects.filter(
                    hospital_id=hospital_id,
                    transaction_type=TransactionType.EXPENSE,
                )
                if date_from:
                    tx_qs = tx_qs.filter(transaction_date__gte=date_from)
                if date_to:
                    tx_qs = tx_qs.filter(transaction_date__lte=date_to)
                if account_id:
                    tx_qs = tx_qs.filter(account_id=account_id)
                if category_id:
                    tx_qs = tx_qs.filter(expense_category_id=category_id)

                total_paid_expenses = tx_qs.aggregate(
                    total=Coalesce(
                        Sum("amount"),
                        Decimal("0.00"),
                        output_field=DecimalField(max_digits=14, decimal_places=2),
                    )
                )["total"]

                by_category = [
                    {
                        "category_id": str(row["expense_category_id"]) if row["expense_category_id"] else None,
                        "category_name": row["expense_category__name"] or "Uncategorized",
                        "total": _money_str(row["total"]),
                        "count": row["count"],
                    }
                    for row in tx_qs.values("expense_category_id", "expense_category__name")
                    .annotate(
                        total=Coalesce(Sum("amount"), Decimal("0.00"), output_field=DecimalField(max_digits=14, decimal_places=2)),
                        count=Count("id"),
                    )
                    .order_by("-total", "expense_category__name")
                ]

                by_account = [
                    {
                        "account_id": str(row["account_id"]),
                        "account_name": row["account__name"],
                        "total": _money_str(row["total"]),
                        "count": row["count"],
                    }
                    for row in tx_qs.values("account_id", "account__name")
                    .annotate(
                        total=Coalesce(Sum("amount"), Decimal("0.00"), output_field=DecimalField(max_digits=14, decimal_places=2)),
                        count=Count("id"),
                    )
                    .order_by("-total", "account__name")
                ]

                exp_qs = Expense.objects.filter(hospital_id=hospital_id)
                if date_from:
                    exp_qs = exp_qs.filter(expense_date__gte=date_from)
                if date_to:
                    exp_qs = exp_qs.filter(expense_date__lte=date_to)
                if account_id:
                    exp_qs = exp_qs.filter(account_id=account_id)
                if category_id:
                    exp_qs = exp_qs.filter(expense_category_id=category_id)

                status_breakdown = [
                    {
                        "status": row["status"],
                        "count": row["count"],
                        "total": _money_str(row["total"]),
                    }
                    for row in exp_qs.values("status")
                    .annotate(
                        count=Count("id"),
                        total=Coalesce(Sum("amount"), Decimal("0.00"), output_field=DecimalField(max_digits=14, decimal_places=2)),
                    )
                    .order_by("status")
                ]

        return Response(
            {
                "total_paid_expenses": _money_str(total_paid_expenses),
                "by_category": by_category,
                "by_account": by_account,
                "status_breakdown": status_breakdown,
            },
            status=status.HTTP_200_OK,
        )


class ReportAccountsView(BaseAccountingAPIView):
    """GET /api/accounting/reports/accounts/"""

    def get(self, request):
        hospital_id = request.hospital_id
        date_from, date_to = _parse_report_date_range(request)

        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                accounts = list(Account.objects.filter(hospital_id=hospital_id).order_by("name"))
                tx_qs = Transaction.objects.filter(hospital_id=hospital_id)
                if date_from:
                    tx_qs = tx_qs.filter(transaction_date__gte=date_from)
                if date_to:
                    tx_qs = tx_qs.filter(transaction_date__lte=date_to)

                tx_by_account = {
                    str(row["account_id"]): row
                    for row in tx_qs.values("account_id").annotate(
                        income_total=Coalesce(
                            Sum("amount", filter=Q(transaction_type=TransactionType.INCOME)),
                            Decimal("0.00"),
                            output_field=DecimalField(max_digits=14, decimal_places=2),
                        ),
                        refund_total=Coalesce(
                            Sum("amount", filter=Q(transaction_type=TransactionType.REFUND)),
                            Decimal("0.00"),
                            output_field=DecimalField(max_digits=14, decimal_places=2),
                        ),
                        expense_total=Coalesce(
                            Sum("amount", filter=Q(transaction_type=TransactionType.EXPENSE)),
                            Decimal("0.00"),
                            output_field=DecimalField(max_digits=14, decimal_places=2),
                        ),
                        tx_count=Count("id"),
                    )
                }

                results = []
                for acct in accounts:
                    agg = tx_by_account.get(str(acct.id))
                    inc = agg["income_total"] if agg else Decimal("0.00")
                    ref = agg["refund_total"] if agg else Decimal("0.00")
                    exp = agg["expense_total"] if agg else Decimal("0.00")
                    net_flow = (inc - ref) - exp
                    derived = acct.opening_balance + net_flow
                    results.append(
                        {
                            "account_id": str(acct.id),
                            "name": acct.name,
                            "account_type": acct.account_type,
                            "account_number": acct.account_number,
                            "is_active": acct.is_active,
                            "opening_balance": _money_str(acct.opening_balance),
                            "income_total": _money_str(inc),
                            "refund_total": _money_str(ref),
                            "net_income_total": _money_str(inc - ref),
                            "expense_total": _money_str(exp),
                            "net_transaction_flow": _money_str(net_flow),
                            "derived_balance": _money_str(derived),
                            "transaction_count": agg["tx_count"] if agg else 0,
                        }
                    )

        return Response(
            {
                "opening_balance_in_ledger": False,
                "reversals_excluded_from_net": True,
                "accounts": results,
            },
            status=status.HTTP_200_OK,
        )


class ReportPeriodicView(BaseAccountingAPIView):
    """GET /api/accounting/reports/periodic/"""

    def get(self, request):
        hospital_id = request.hospital_id
        period = (request.query_params.get("period") or "monthly").strip().lower()
        trunc_map = {
            "daily": TruncDay,
            "monthly": TruncMonth,
            "yearly": TruncYear,
        }
        if period not in trunc_map:
            raise ValidationError({"period": "period must be 'daily', 'monthly', or 'yearly'."})

        date_from, date_to = _parse_report_date_range(
            request,
            max_daily_days=366 if period == "daily" else None,
        )
        account_id = (request.query_params.get("account_id") or "").strip()
        if account_id:
            account_id = _parse_uuid_param(account_id, "account_id")

        trunc_fn = trunc_map[period]

        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                qs = Transaction.objects.filter(hospital_id=hospital_id)
                if date_from:
                    qs = qs.filter(transaction_date__gte=date_from)
                if date_to:
                    qs = qs.filter(transaction_date__lte=date_to)
                if account_id:
                    qs = qs.filter(account_id=account_id)

                rows = list(
                    qs.annotate(bucket=trunc_fn("transaction_date"))
                    .values("bucket")
                    .annotate(
                        income=Coalesce(
                            Sum("amount", filter=Q(transaction_type=TransactionType.INCOME)),
                            Decimal("0.00"),
                            output_field=DecimalField(max_digits=14, decimal_places=2),
                        ),
                        refunds=Coalesce(
                            Sum("amount", filter=Q(transaction_type=TransactionType.REFUND)),
                            Decimal("0.00"),
                            output_field=DecimalField(max_digits=14, decimal_places=2),
                        ),
                        expenses=Coalesce(
                            Sum("amount", filter=Q(transaction_type=TransactionType.EXPENSE)),
                            Decimal("0.00"),
                            output_field=DecimalField(max_digits=14, decimal_places=2),
                        ),
                    )
                    .order_by("bucket")
                )

        series = []
        for row in rows:
            bucket = row["bucket"]
            if period == "daily":
                label = bucket.strftime("%Y-%m-%d")
            elif period == "monthly":
                label = bucket.strftime("%Y-%m")
            else:
                label = bucket.strftime("%Y")
            inc = row["income"]
            ref = row["refunds"]
            net_inc = inc - ref
            exp = row["expenses"]
            series.append(
                {
                    "period": label,
                    "gross_income": _money_str(inc),
                    "refunds": _money_str(ref),
                    "income": _money_str(net_inc),
                    "expenses": _money_str(exp),
                    "net": _money_str(net_inc - exp),
                }
            )

        return Response({"period": period, "series": series}, status=status.HTTP_200_OK)


class PaymentRefundCreateView(BaseAccountingAPIView):
    """POST /api/accounting/payments/<uuid:payment_id>/refund/"""

    def post(self, request, payment_id):
        hospital_id = request.hospital_id
        serializer = RecordRefundInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data

        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                if not Payment.objects.filter(id=payment_id, hospital_id=hospital_id).exists():
                    raise NotFound("Payment not found in this hospital.")

        actor_id = request.active_employee.id if getattr(request, "active_employee", None) else request.user.id
        refund, created = record_payment_refund(
            hospital_id=hospital_id,
            payment_id=payment_id,
            amount=v["amount"],
            received_by_hospital_user_id=actor_id,
            idempotency_key=v["idempotency_key"],
            method=v.get("method"),
            reference_no=v.get("reference_no", ""),
            description=v.get("description", ""),
        )
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                hydrated_inv = (
                    Invoice.objects.filter(id=refund.invoice_id, hospital_id=hospital_id)
                    .prefetch_related("items", "payments")
                    .get()
                )
                refund_data = PaymentSerializer(refund).data
                invoice_data = InvoiceSerializer(hydrated_inv).data

        return Response(
            {"created": created, "refund": refund_data, "invoice": invoice_data},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class PaymentRefundListView(BaseAccountingAPIView):
    """GET /api/accounting/payments/<uuid:payment_id>/refunds/"""

    def get(self, request, payment_id):
        hospital_id = request.hospital_id
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                if not Payment.objects.filter(id=payment_id, hospital_id=hospital_id).exists():
                    raise NotFound("Payment not found in this hospital.")
                refunds = list(
                    Payment.objects.filter(
                        hospital_id=hospital_id,
                        refunded_payment_id=payment_id,
                        kind=PaymentKind.REFUND,
                    ).order_by("paid_at", "id")
                )
                data = PaymentSerializer(refunds, many=True).data
        return Response(data, status=status.HTTP_200_OK)


class InvoiceVoidView(BaseAccountingAPIView):
    """POST /api/accounting/invoices/<uuid:invoice_id>/void/"""

    def post(self, request, invoice_id):
        hospital_id = request.hospital_id
        serializer = VoidInvoiceInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                if not Invoice.objects.filter(id=invoice_id, hospital_id=hospital_id).exists():
                    raise NotFound("Invoice not found in this hospital.")

        actor_id = request.active_employee.id if getattr(request, "active_employee", None) else request.user.id
        invoice = void_invoice(
            hospital_id=hospital_id,
            invoice_id=invoice_id,
            void_reason=serializer.validated_data["void_reason"],
            voided_by_hospital_user_id=actor_id,
        )
        with transaction.atomic():
            with accounting_rls_context(hospital_id):
                hydrated = (
                    Invoice.objects.filter(id=invoice.id, hospital_id=hospital_id)
                    .prefetch_related("items", "payments")
                    .get()
                )
                data = InvoiceSerializer(hydrated).data
        return Response(data, status=status.HTTP_200_OK)
