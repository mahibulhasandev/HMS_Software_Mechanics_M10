"""Review-only billing adapters. No HTTP exposure or database role switching.

Requires a team-approved execution identity. Current prices for Clinic and
zero-discount, completed sales for Pharmacy are provisional test policies.
Source lifecycle protection after commit is outside this module.
"""
from decimal import Decimal
from uuid import UUID
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from .access_policy import membership_is_authorized
from .billing_contract import BillingSourceSnapshot
from .billing_service import add_verified_source_item
from .models import AccountingMembership, Invoice, InvoiceStatus


def _authorized_invoice(user, hospital_id, invoice_id, source_id, department_id):
    for value in (hospital_id, invoice_id, source_id, department_id):
        if not isinstance(value, UUID) or not value.int:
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
        id=invoice_id, hospital_id=hospital_id, status=InvoiceStatus.DRAFT,
    ).first()
    if invoice is None:
        raise ValidationError("A draft invoice in this hospital is required.")
    return invoice


def _department(hospital_id, department_id, kind):
    from apps.core.models import Department
    if not Department.objects.select_for_update().filter(
        id=department_id, hospital_id=hospital_id, is_active=True,
        department_type=kind,
    ).exists():
        raise ValidationError("Invalid billing department.")


def _patient_visit(invoice, hospital_id, patient_id, visit_id):
    from apps.patients.models import Patient, PatientVisit
    if not patient_id or invoice.patient_id != patient_id or invoice.patient_visit_id != visit_id:
        raise ValidationError("Invoice patient or visit does not match billing source.")
    if not Patient.objects.select_for_update().filter(id=patient_id, hospital_id=hospital_id).exists():
        raise ValidationError("Invalid patient.")
    if visit_id is not None:
        visit = PatientVisit.objects.select_for_update().filter(
            id=visit_id, hospital_id=hospital_id, patient_id=patient_id,
        ).exclude(status=PatientVisit.Status.CANCELLED).first()
        if visit is None:
            raise ValidationError("Invalid or cancelled visit.")
        return visit
    return None


@transaction.atomic
def add_clinic_billing_item(*, user, hospital_id, invoice_id, source_id, department_id):
    """Completed OPD appointment only; current fee, not historical booking fee."""
    from apps.clinic.models import Appointment, Consultation
    from apps.core.models import DepartmentType, Employee
    from apps.doctors.models import Doctor, DoctorDepartment
    from apps.patients.models import PatientVisit
    invoice = _authorized_invoice(user, hospital_id, invoice_id, source_id, department_id)
    appointment = Appointment.objects.select_for_update().filter(
        id=source_id, hospital_id=hospital_id, status=Appointment.Status.COMPLETED,
    ).first()
    if appointment is None or appointment.patient_visit_id is None:
        raise ValidationError("A completed appointment with a visit is required.")
    visit = _patient_visit(invoice, hospital_id, appointment.patient_id, appointment.patient_visit_id)
    if visit.visit_type != PatientVisit.VisitType.OPD or visit.status != PatientVisit.Status.COMPLETED:
        raise ValidationError("Only completed regular OPD visits are supported in this pilot.")
    if not Consultation.objects.select_for_update().filter(
        appointment_id=appointment.id, hospital_id=hospital_id,
        patient_visit_id=visit.id, doctor_id=appointment.doctor_id,
    ).exists():
        raise ValidationError("Matching consultation is required.")
    doctor = Doctor.objects.select_for_update().filter(id=appointment.doctor_id, hospital_id=hospital_id).first()
    if doctor is None or not DoctorDepartment.objects.select_for_update().filter(
        id=doctor.department_id, hospital_id=hospital_id,
    ).exists():
        raise ValidationError("Invalid doctor or doctor department.")
    # DoctorDepartment and Core.Department are different tables. Use the linked
    # employee's current Core department, not the DoctorDepartment UUID.
    if not doctor.employee_id or not Employee.objects.select_for_update().filter(
        id=doctor.employee_id, hospital_id=hospital_id, role="doctor", department_id=department_id,
    ).exists():
        raise ValidationError("Doctor has no matching Core clinical department.")
    _department(hospital_id, department_id, DepartmentType.CLINICAL)
    return add_verified_source_item(invoice_id=invoice.id, hospital_id=hospital_id,
        snapshot=BillingSourceSnapshot(source_kind="clinic", source_id=appointment.id,
            hospital_id=hospital_id, patient_id=appointment.patient_id, patient_visit_id=visit.id,
            department_id=department_id, description="Doctor consultation", quantity=1,
            unit_price=doctor.consultation_fee))


@transaction.atomic
def add_pharmacy_sale(*, user, hospital_id, invoice_id, source_id, department_id):
    """Post a whole completed, patient-linked, zero-discount sale atomically.

    source_id is MedicineSale.id, not an individual item. Do not alter stock,
    sale status or Pharmacy.invoice_id. The Pharmacy owner must handle these.
    """
    from apps.core.models import DepartmentType
    from apps.clinic.models import Prescription, PrescriptionItem, Consultation
    from apps.pharmacy.models import MedicineSale, MedicineSaleItem, MedicineBatch, Medicine
    invoice = _authorized_invoice(user, hospital_id, invoice_id, source_id, department_id)
    sale = MedicineSale.objects.select_for_update().filter(
        id=source_id, hospital_id=hospital_id, status=MedicineSale.Status.COMPLETED,
    ).first()
    if sale is None or not sale.patient_id:
        raise ValidationError("A completed patient-linked sale is required.")
    if sale.invoice_id is not None and sale.invoice_id != invoice.id:
        raise ValidationError("Sale is linked to another invoice.")
    if sale.discount != 0 or invoice.discount != 0:
        raise ValidationError("Discounted sales or invoices require an approved allocation policy.")
    visit_id = None
    if sale.prescription_id:
        rx = Prescription.objects.select_for_update().filter(id=sale.prescription_id, hospital_id=hospital_id).first()
        consultation = Consultation.objects.select_for_update().filter(id=rx.consultation_id, hospital_id=hospital_id).first() if rx else None
        if consultation is None:
            raise ValidationError("Invalid sale prescription.")
        visit_id = consultation.patient_visit_id
    _patient_visit(invoice, hospital_id, sale.patient_id, visit_id)
    _department(hospital_id, department_id, DepartmentType.PHARMACY)
    items = list(MedicineSaleItem.objects.select_for_update().filter(sale_id=sale.id).order_by("id"))
    if not items:
        raise ValidationError("Sale has no items.")
    snapshots = []
    total = Decimal("0.00")
    for item in items:
        if item.hospital_id != hospital_id or item.discount != 0 or item.quantity <= 0 or item.unit_price < 0:
            raise ValidationError("Invalid or discounted sale item.")
        if item.total_price != item.unit_price * item.quantity:
            raise ValidationError("Sale item total is inconsistent.")
        batch = MedicineBatch.objects.select_for_update().filter(id=item.batch_id, hospital_id=hospital_id).first()
        medicine = Medicine.objects.select_for_update().filter(id=batch.medicine_id, hospital_id=hospital_id).first() if batch else None
        if medicine is None:
            raise ValidationError("Invalid medicine or batch.")
        if item.prescription_item_id and (not sale.prescription_id or not PrescriptionItem.objects.select_for_update().filter(
            id=item.prescription_item_id, hospital_id=hospital_id, prescription_id=sale.prescription_id,
            medicine_id=medicine.id,
        ).exists()):
            raise ValidationError("Invalid prescription item linkage.")
        total += item.total_price
        snapshots.append(BillingSourceSnapshot(source_kind="pharmacy", source_id=item.id,
            hospital_id=hospital_id, patient_id=sale.patient_id, patient_visit_id=visit_id,
            department_id=department_id, description=medicine.name, quantity=item.quantity,
            unit_price=item.unit_price))
    if sale.subtotal != total or sale.total_amount != total:
        raise ValidationError("Sale header totals are inconsistent.")
    return [add_verified_source_item(invoice_id=invoice.id, hospital_id=hospital_id, snapshot=s) for s in snapshots]
