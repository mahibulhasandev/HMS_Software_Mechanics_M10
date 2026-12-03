from django.urls import include, path

from apps.accounting.views import (
    AccountListView,
    InvoiceConsultationChargeView,
    InvoiceDetailView,
    InvoiceDiagnosticChargeView,
    InvoiceIssueView,
    InvoiceListView,
    InvoicePaymentListCreateView,
    InvoicePharmacyChargeView,
    InvoiceSettlementStatusView,
    VisitInvoiceListView,
)

urlpatterns = [
    path("ledger/", include("apps.accounting.ledger_urls")),
    path("accounts/", AccountListView.as_view(), name="accounting-account-list"),
    path("invoices/", InvoiceListView.as_view(), name="accounting-invoice-list"),
    path("invoices/<uuid:invoice_id>/", InvoiceDetailView.as_view(), name="accounting-invoice-detail"),
    path("invoices/<uuid:invoice_id>/issue/", InvoiceIssueView.as_view(), name="accounting-invoice-issue"),
    path("invoices/<uuid:invoice_id>/charges/consultation/", InvoiceConsultationChargeView.as_view(), name="accounting-invoice-charge-consultation"),
    path("invoices/<uuid:invoice_id>/charges/diagnostic/", InvoiceDiagnosticChargeView.as_view(), name="accounting-invoice-charge-diagnostic"),
    path("invoices/<uuid:invoice_id>/charges/pharmacy/", InvoicePharmacyChargeView.as_view(), name="accounting-invoice-charge-pharmacy"),
    path("invoices/<uuid:invoice_id>/payments/", InvoicePaymentListCreateView.as_view(), name="accounting-invoice-payments"),
    path("invoices/<uuid:invoice_id>/settlement-status/", InvoiceSettlementStatusView.as_view(), name="accounting-invoice-settlement-status"),
    path("visits/<uuid:patient_visit_id>/invoices/", VisitInvoiceListView.as_view(), name="accounting-visit-invoices"),
]
