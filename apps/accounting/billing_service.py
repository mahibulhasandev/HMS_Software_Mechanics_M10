"""Internal insertion service for a trusted departmental adapter.

An adapter MUST verify source existence, tenant, patient, visit, department,
price and billable status under an approved database access policy before
calling this service, with concurrency protection. This module does not do
that verification. Never build a snapshot directly from HTTP input.
No public API or real department adapter is enabled by this foundation.
"""
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from .billing_contract import BillingSourceSnapshot
from .models import Invoice, InvoiceStatus
from .ledger_services import _add_invoice_item


_SOURCE_FIELDS = {
    "clinic": "appointment_id",
    "diagnostic": "test_order_item_id",
    "pharmacy": "medicine_sale_item_id",
}
_SOURCE_UNIQUE_CONSTRAINTS = {
    "uq_inv_item_appt_active",
    "uq_inv_item_test_active",
    "uq_inv_item_medicine_active",
}


@transaction.atomic
def add_verified_source_item(*, invoice_id, hospital_id, snapshot):
    """Insert a trusted snapshot into a matching draft invoice.

    Caller must be authorized for this hospital. Duplicate active source
    charges are rejected, including retries; idempotent response semantics
    are not yet defined. Patient and visit matching is deliberately strict.
    """
    if not isinstance(snapshot, BillingSourceSnapshot):
        raise ValidationError("A trusted billing snapshot is required.")
    if not isinstance(snapshot.source_kind, str) or snapshot.source_kind not in _SOURCE_FIELDS:
        raise ValidationError("Unsupported billing source kind.")
    for value in (invoice_id, hospital_id, snapshot.source_id,
                  snapshot.hospital_id, snapshot.patient_id, snapshot.department_id):
        if not isinstance(value, UUID) or value.int == 0:
            raise ValidationError("Valid non-zero UUID references are required.")
    if snapshot.patient_visit_id is not None and (
        not isinstance(snapshot.patient_visit_id, UUID) or snapshot.patient_visit_id.int == 0
    ):
        raise ValidationError("Invalid visit reference.")
    if snapshot.hospital_id != hospital_id:
        raise ValidationError("Billing source does not belong to this hospital.")

    invoice = Invoice.objects.select_for_update().get(
        id=invoice_id, hospital_id=hospital_id,
    )
    if invoice.status != InvoiceStatus.DRAFT:
        raise ValidationError("Items can only be added to draft invoices.")
    if invoice.patient_id != snapshot.patient_id or invoice.patient_visit_id != snapshot.patient_visit_id:
        raise ValidationError("Invoice patient or visit does not match billing source.")

    try:
        # The private service has its own atomic savepoint; a duplicate
        # rolls back the insertion before this exception is translated.
        return _add_invoice_item(
            invoice_id=invoice.id,
            hospital_id=hospital_id,
            department_id=snapshot.department_id,
            description=snapshot.description,
            quantity=snapshot.quantity,
            unit_price=snapshot.unit_price,
            source_fields={_SOURCE_FIELDS[snapshot.source_kind]: snapshot.source_id},
        )
    except IntegrityError as exc:
        constraint = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)
        if constraint in _SOURCE_UNIQUE_CONSTRAINTS:
            raise ValidationError("This billing source already has an active invoice item.") from exc
        raise
