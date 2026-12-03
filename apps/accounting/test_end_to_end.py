
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.test import TestCase
from django.utils import timezone

from apps.accounting._test_helpers import (
    create_test_user,
    create_test_membership,
)
from apps.accounting.models import (
    Account,
    Invoice,
    Payment,
    Expense,
    Transaction,
)
from apps.hospitals.models import Hospital


class AccountingEndToEndTests(TestCase):

    BASE = "/api/accounting/ledger/"

    @classmethod
    def setUpTestData(cls):
        cls.hospital = Hospital.objects.create(
            name="End-to-End Hospital",
            registration_number="E2E-HOSP-A",
            address="Test Address",
            phone="01700000001",
            email="e2e@example.test",
            timezone="Asia/Dhaka",
        )

        cls.other_hospital = Hospital.objects.create(
            name="Other End-to-End Hospital",
            registration_number="E2E-HOSP-B",
            address="Test Address",
            phone="01700000002",
            email="e2e-other@example.test",
            timezone="Asia/Dhaka",
        )

        cls.accountant = create_test_user(
            email="e2e-accountant@example.test"
        )
        cls.admin = create_test_user(
            email="e2e-admin@example.test"
        )
        cls.other_user = create_test_user(
            email="e2e-other-user@example.test"
        )

        for user, hospital, role in (
            (cls.accountant, cls.hospital, "accountant"),
            (cls.admin, cls.hospital, "admin"),
            (
                cls.other_user,
                cls.other_hospital,
                "accountant",
            ),
        ):
            create_test_membership(
                user=user,
                hospital=hospital,
                role=role,
                is_active=True,
            )

    def post(self, path, data, expected=200, **headers):
        response = self.client.post(
            self.BASE + path,
            data,
            content_type="application/json",
            **headers,
        )

        self.assertEqual(
            response.status_code,
            expected,
            response.content,
        )

        return response.json()

    def get(self, path, data=None, expected=200):
        response = self.client.get(
            self.BASE + path,
            data or {},
        )

        self.assertEqual(
            response.status_code,
            expected,
            response.content,
        )

        return response.json()

    def assert_money(self, actual, expected):
        self.assertEqual(
            Decimal(str(actual)),
            Decimal(expected),
        )

    def test_complete_accounting_workflow(self):
        self.client.force_login(self.accountant)

        today = timezone.localdate()

        period = {
            "date_from": (
                today - timedelta(days=1)
            ).isoformat(),
            "date_to": (
                today + timedelta(days=1)
            ).isoformat(),
        }

        department_id = str(uuid4())

        # 1. Create account.
        account = self.post(
            "accounts/",
            {
                "name": "E2E Cash Account",
                "account_type": "cash",
                "account_number": "E2E-CASH-001",
                "opening_balance": "1000.00",
                "is_active": True,
            },
            expected=201,
        )["account"]

        account_id = account["id"]

        # 2. Create income and expense categories.
        self.post(
            "income-categories/",
            {
                "name": "Consultation Income",
                "department_id": department_id,
            },
            expected=201,
        )

        category = self.post(
            "expense-categories/",
            {"name": "Hospital Supplies"},
            expected=201,
        )["category"]

        # 3. Create invoice.
        invoice = self.post(
            "invoices/",
            {"invoice_number": "E2E-INV-001"},
            expected=201,
        )["invoice"]

        invoice_id = invoice["id"]

        # 4. Add invoice items.
        for description, quantity, price in (
            ("Consultation Fee", 1, "500.00"),
            ("Hospital Service", 2, "500.00"),
        ):
            self.post(
                f"invoices/{invoice_id}/items/",
                {
                    "department_id": department_id,
                    "description": description,
                    "quantity": quantity,
                    "unit_price": price,
                },
                expected=201,
            )

        # 5. Issue invoice.
        issued = self.post(
            f"invoices/{invoice_id}/issue/",
            {},
        )["invoice"]

        self.assertEqual(issued["status"], "issued")
        self.assert_money(issued["total"], "1500.00")

        # 6. Receive payment and retry.
        payment_data = {
            "payment_id": str(uuid4()),
            "invoice_id": invoice_id,
            "account_id": account_id,
            "amount": "1500.00",
            "method": "cash",
            "reference_no": "E2E-PAY-001",
        }

        payment = self.post(
            "payments/",
            payment_data,
        )["payment"]

        replay = self.post(
            "payments/",
            payment_data,
        )["payment"]

        self.assertEqual(payment["id"], replay["id"])

        # 7. Refund and retry.
        refund_data = {
            "refund_id": str(uuid4()),
            "original_payment_id": payment["id"],
            "amount": "200.00",
            "method": "cash",
            "reference_no": "E2E-REF-001",
        }

        refund = self.post(
            "refunds/",
            refund_data,
        )["payment"]

        refund_replay = self.post(
            "refunds/",
            refund_data,
        )["payment"]

        self.assertEqual(
            refund["id"],
            refund_replay["id"],
        )

        # 8. Create expense with idempotency.
        expense_data = {
            "expense_category_id": category["id"],
            "account_id": account_id,
            "amount": "300.00",
            "description": "Hospital supplies purchase",
            "expense_date": today.isoformat(),
        }

        key = str(uuid4())

        expense = self.post(
            "expenses/",
            expense_data,
            expected=201,
            HTTP_IDEMPOTENCY_KEY=key,
        )["expense"]

        expense_replay = self.post(
            "expenses/",
            expense_data,
            HTTP_IDEMPOTENCY_KEY=key,
        )["expense"]

        expense_id = expense["id"]

        self.assertEqual(
            expense_id,
            expense_replay["id"],
        )

        # 9. Submit expense.
        submitted = self.post(
            f"expenses/{expense_id}/submit/",
            {},
        )["expense"]

        self.assertEqual(
            submitted["status"],
            "pending_approval",
        )

        # Accountant cannot approve.
        self.post(
            f"expenses/{expense_id}/approve/",
            {},
            expected=403,
        )

        # 10. Administrator approval.
        self.client.force_login(self.admin)

        approved = self.post(
            f"expenses/{expense_id}/approve/",
            {},
        )["expense"]

        self.assertEqual(
            approved["status"],
            "approved",
        )

        # 11. Accountant records expense payment.
        self.client.force_login(self.accountant)

        paid = self.post(
            f"expenses/{expense_id}/pay/",
            {"payment_confirmed": True},
        )["expense"]

        self.assertEqual(paid["status"], "paid")

        # 12. Verify financial database state.
        invoice_record = Invoice.objects.get(
            pk=invoice_id,
            hospital_id=self.hospital.pk,
        )

        self.assert_money(
            invoice_record.total,
            "1500.00",
        )
        self.assert_money(
            invoice_record.amount_paid,
            "1300.00",
        )
        self.assertEqual(
            invoice_record.status,
            "partially_paid",
        )

        self.assertEqual(
            Payment.objects.filter(
                hospital_id=self.hospital.pk
            ).count(),
            2,
        )

        self.assertEqual(
            Expense.objects.filter(
                hospital_id=self.hospital.pk
            ).count(),
            1,
        )

        entries = Transaction.objects.filter(
            hospital_id=self.hospital.pk
        )

        self.assertEqual(entries.count(), 3)

        self.assertCountEqual(
            entries.values_list(
                "transaction_type", "amount"
            ),
            [
                ("income", Decimal("1500.00")),
                ("refund", Decimal("200.00")),
                ("expense", Decimal("300.00")),
            ],
        )

        # 13. Verify ledger API.
        ledger = self.get("transactions/")

        self.assertEqual(ledger["count"], 3)

        self.assertEqual(
            {row["id"] for row in ledger["transactions"]},
            {str(row.pk) for row in entries},
        )

        # 14. Verify account balance.
        balance = self.get(
            f"accounts/{account_id}/balance/"
        )["account"]

        self.assert_money(
            balance["opening_balance"],
            "1000.00",
        )
        self.assert_money(
            balance["net_movement"],
            "1000.00",
        )
        self.assert_money(
            balance["current_balance"],
            "2000.00",
        )

        # 15. Verify financial report.
        report = self.get(
            "reports/financial-summary/",
            period,
        )["summary"]

        for field, expected in (
            ("income", "1500.00"),
            ("refund", "200.00"),
            ("expense", "300.00"),
            ("net_movement", "1000.00"),
        ):
            self.assert_money(report[field], expected)

        self.assertEqual(
            report["transaction_count"],
            3,
        )

        # 16. Verify dashboard.
        dashboard = self.get(
            "dashboard/",
            period,
        )

        self.assert_money(
            dashboard["account_summary"][
                "total_current_balance"
            ],
            "2000.00",
        )

        self.assert_money(
            dashboard["invoice_summary"][
                "outstanding_amount"
            ],
            "200.00",
        )

        self.assertEqual(
            dashboard["invoice_summary"][
                "outstanding_invoice_count"
            ],
            1,
        )

        self.assert_money(
            dashboard["financial_summary"][
                "summary"
            ]["net_movement"],
            "1000.00",
        )

        self.assertEqual(
            dashboard["expense_summary"][
                "pending_approval_count"
            ],
            0,
        )

        self.assertEqual(
            dashboard["expense_summary"][
                "approved_unpaid_count"
            ],
            0,
        )

        # 17. Verify tenant isolation.
        self.client.force_login(self.other_user)

        self.assertEqual(
            self.get("transactions/")["count"],
            0,
        )

        self.assertEqual(
            self.get("invoices/")["invoices"],
            [],
        )

        self.get(
            f"accounts/{account_id}/balance/",
            expected=404,
        )

        other_report = self.get(
            "reports/financial-summary/",
            period,
        )["summary"]

        self.assert_money(
            other_report["net_movement"],
            "0.00",
        )

        self.assertEqual(entries.count(), 3)
