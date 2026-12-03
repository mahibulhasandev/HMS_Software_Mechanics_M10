"""Review-only internal adapter. No HTTP endpoint or role elevation.

Requires an approved execution identity with clinical reads/row locks and
Accounting writes. The development database owner is not a production design.
Never call by switching out of hms_app in an Accounting request.
"""
from uuid import UUID

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from .access_policy import membership_is_authorized
from .billing_contract import BillingSourceSnapshot
from .billing_service import add_verified_source_item
from .models import AccountingMembership, Invoice, InvoiceStatus


@transaction.atomic
def add_diagnostic_billing_item(*, user, hospital_id, invoice_id, source_id, department_id):
    """Bill one existing test order item using its recorded price, not client input.

    An authenticated server-side caller supplies user. The requested department
    must be active, Diagnostic-type and in the same hospital; choosing among
    multiple such departments remains a team policy. Repeated charges are rejected.
    Source changes after commit still require Diagnostic-side lifecycle protection.
    """
    from apps.core.models import Department, DepartmentType
    from apps.diagnostic.models import DiagnosticTest, TestOrder, TestOrderItem
    from apps.patients.models import Patient, PatientVisit

    for value in (hospital_id, invoice_id, source_id, department_id):
        if not isinstance(value, UUID) or value.int == 0:
            raise ValidationError("Valid non-zero UUID references are required.")
    if not getattr(user, "is_authenticated", False) or not getattr(user, "pk", None):
        raise PermissionDenied("Accounting write access required.")
    if not get_user_model().objects.filter(pk=user.pk, is_active=True).exists():
        raise PermissionDenied("Accounting write access required.")
    membership = AccountingMembership.objects.filter(
        user_id=user.pk, hospital_id=hospital_id, is_active=True,
        role__in=[AccountingMembership.Role.ADMIN, AccountingMembership.Role.ACCOUNTANT],
    ).first()
    if membership is None or not membership_is_authorized(membership):
        raise PermissionDenied("Accounting write access required.")

    invoice = Invoice.objects.select_for_update().filter(
        id=invoice_id, hospital_id=hospital_id,
    ).first()
    if invoice is None or invoice.status != InvoiceStatus.DRAFT:
        raise ValidationError("A draft invoice in this hospital is required.")

    # Lock order first, then item, and recheck membership in that order.
    order_id = TestOrderItem.objects.filter(
        id=source_id, hospital_id=hospital_id,
    ).values_list("test_order_id", flat=True).first()
    order = TestOrder.objects.select_for_update().filter(
        id=order_id, hospital_id=hospital_id,
    ).first() if order_id else None
    if order is None or not order.patient_id or order.status not in (
        TestOrder.Status.PENDING, TestOrder.Status.SAMPLE_COLLECTED,
        TestOrder.Status.PROCESSING, TestOrder.Status.COMPLETED,
    ):
        raise ValidationError("No billable diagnostic source in this hospital.")
    item = TestOrderItem.objects.select_for_update().filter(
        id=source_id, hospital_id=hospital_id, test_order_id=order.id,
        status__in=[TestOrderItem.Status.ORDERED, TestOrderItem.Status.SAMPLE_COLLECTED,
                    TestOrderItem.Status.PROCESSING, TestOrderItem.Status.COMPLETED],
    ).first()
    if item is None:
        raise ValidationError("No billable diagnostic source in this hospital.")
    if invoice.patient_id != order.patient_id or invoice.patient_visit_id != order.patient_visit_id:
        raise ValidationError("Invoice patient or visit does not match billing source.")
    if not Patient.objects.select_for_update().filter(
        id=order.patient_id, hospital_id=hospital_id,
    ).exists():
        raise ValidationError("Invalid source patient.")
    if order.patient_visit_id is not None and not PatientVisit.objects.select_for_update().filter(
        id=order.patient_visit_id, hospital_id=hospital_id, patient_id=order.patient_id,
    ).exists():
        raise ValidationError("Invalid source visit.")
    if not Department.objects.select_for_update().filter(
        id=department_id, hospital_id=hospital_id, is_active=True,
        department_type=DepartmentType.DIAGNOSTIC,
    ).exists():
        raise ValidationError("An active Diagnostic department in this hospital is required.")
    test = DiagnosticTest.objects.select_for_update().filter(
        id=item.diagnostic_test_id, hospital_id=hospital_id,
    ).first()
    if test is None:
        raise ValidationError("Invalid source diagnostic test.")
    return add_verified_source_item(
        invoice_id=invoice.id, hospital_id=hospital_id,
        snapshot=BillingSourceSnapshot(
            source_kind="diagnostic", source_id=item.id, hospital_id=hospital_id,
            patient_id=order.patient_id, patient_visit_id=order.patient_visit_id,
            department_id=department_id, description=test.name, quantity=1,
            unit_price=item.price_at_order,
        ),
    )
