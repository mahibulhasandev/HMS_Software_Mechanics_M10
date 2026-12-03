from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import (
    BloodDonation,
    BloodDonor,
    BloodIssue,
    BloodRequest,
    BloodRequestItem,
    BloodScreeningTest,
    BloodTransfer,
    BloodTransferItem,
    BloodUnit,
    CrossmatchTest,
    HospitalConnection,
)


@transaction.atomic
def record_blood_donation(*, donor, volume_ml, collected_by=None, donated_at=None):
    """Create a BloodDonation and update the donor's last_donation_date."""
    if donor.eligibility_status != BloodDonor.EligibilityStatus.ELIGIBLE:
        raise ValidationError({"donor": "Donor is not currently eligible to donate."})

    donation_time = donated_at or timezone.now()
    donation = BloodDonation(
        hospital=donor.hospital,
        donor=donor,
        collected_by=collected_by,
        donated_at=donation_time,
        volume_ml=volume_ml,
        status=BloodDonation.Status.COLLECTED,
    )
    donation.full_clean()
    donation.save()

    donor.last_donation_date = donation_time.date()
    donor.save(update_fields=["last_donation_date", "updated_at"])
    return donation


@transaction.atomic
def sync_unit_status_from_screening(blood_unit):
    """
    Update a BloodUnit's status based on its infectious disease screening results:
    - Any POSITIVE result -> DISCARDED
    - At least one test and all NEGATIVE (while in QUARANTINE and not expired) -> AVAILABLE
    """
    tests = list(blood_unit.screening_tests.all())
    if not tests:
        return blood_unit

    if any(t.result == BloodScreeningTest.Result.POSITIVE for t in tests):
        if blood_unit.status not in (BloodUnit.Status.ISSUED, BloodUnit.Status.TRANSFERRED):
            blood_unit.status = BloodUnit.Status.DISCARDED
            blood_unit.save(update_fields=["status", "updated_at"])
        return blood_unit

    if (
        blood_unit.status == BloodUnit.Status.QUARANTINE
        and all(t.result == BloodScreeningTest.Result.NEGATIVE for t in tests)
        and blood_unit.expiry_date >= timezone.localdate()
    ):
        blood_unit.status = BloodUnit.Status.AVAILABLE
        blood_unit.save(update_fields=["status", "updated_at"])

    return blood_unit


def sync_blood_request_status(blood_request):
    """Recompute BloodRequest status from its items' allocated vs requested quantities."""
    if blood_request.status == BloodRequest.Status.CANCELLED:
        return blood_request

    totals = blood_request.items.aggregate(
        requested=Sum("quantity_units"),
        allocated=Sum("quantity_allocated"),
    )
    requested = totals["requested"] or 0
    allocated = totals["allocated"] or 0

    if requested > 0 and allocated >= requested:
        new_status = BloodRequest.Status.FULFILLED
    elif allocated > 0:
        new_status = BloodRequest.Status.PARTIALLY_FULFILLED
    else:
        new_status = BloodRequest.Status.PENDING

    if blood_request.status != new_status:
        blood_request.status = new_status
        blood_request.save(update_fields=["status", "updated_at"])
    return blood_request


@transaction.atomic
def issue_blood_unit(*, crossmatch_test, issued_by=None, blood_request=None):
    """
    Issue a compatible BloodUnit to a Patient based on a valid CrossmatchTest.
    Enforces compatibility, crossmatch validity, unit availability, and expiry.
    """
    unit = BloodUnit.objects.select_for_update().get(pk=crossmatch_test.blood_unit_id)
    now = timezone.now()

    if crossmatch_test.result != CrossmatchTest.Result.COMPATIBLE:
        raise ValidationError(
            {"crossmatch_test": "Cannot issue blood without a compatible crossmatch."}
        )
    if crossmatch_test.valid_until <= now:
        raise ValidationError({"crossmatch_test": "Crossmatch test has expired."})
    if unit.expiry_date < timezone.localdate():
        raise ValidationError({"blood_unit": "Cannot issue an expired blood unit."})
    if unit.status not in (BloodUnit.Status.AVAILABLE, BloodUnit.Status.RESERVED):
        raise ValidationError(
            {"blood_unit": f"Blood unit is not available for issue (status: {unit.status})."}
        )

    target_request = blood_request
    if target_request is None and crossmatch_test.blood_request_item_id:
        target_request = crossmatch_test.blood_request_item.blood_request

    issue = BloodIssue(
        hospital=unit.hospital,
        blood_unit=unit,
        patient=crossmatch_test.patient,
        crossmatch_test=crossmatch_test,
        crossmatch_result=crossmatch_test.result,
        blood_request=target_request,
        issued_by=issued_by,
        issued_at=now,
        status=BloodIssue.Status.ISSUED,
    )
    issue.full_clean()
    issue.save()

    unit.status = BloodUnit.Status.ISSUED
    unit.save(update_fields=["status", "updated_at"])

    if crossmatch_test.blood_request_item_id:
        req_item = BloodRequestItem.objects.select_for_update().get(
            pk=crossmatch_test.blood_request_item_id
        )
        if req_item.quantity_allocated < req_item.quantity_units:
            req_item.quantity_allocated += 1
            req_item.save(update_fields=["quantity_allocated"])
        sync_blood_request_status(req_item.blood_request)

    return issue


@transaction.atomic
def respond_to_hospital_connection(*, connection, new_status, responded_by=None):
    """Accept, reject, or revoke an inter-hospital partnership connection."""
    allowed_transitions = {
        HospitalConnection.Status.PENDING: {
            HospitalConnection.Status.ACCEPTED,
            HospitalConnection.Status.REJECTED,
        },
        HospitalConnection.Status.ACCEPTED: {HospitalConnection.Status.REVOKED},
    }
    if new_status not in allowed_transitions.get(connection.status, set()):
        raise ValidationError(
            {"status": f"Cannot transition connection from {connection.status} to {new_status}."}
        )

    connection.status = new_status
    connection.responded_at = timezone.now()
    if responded_by is not None:
        connection.responded_by = responded_by
    connection.full_clean()
    connection.save()
    return connection


@transaction.atomic
def dispatch_blood_transfer(*, transfer):
    """Mark a BloodTransfer as dispatched and lock/transition all included units."""
    if transfer.status != BloodTransfer.Status.PREPARING:
        raise ValidationError(
            {"status": f"Only preparing transfers can be dispatched (current: {transfer.status})."}
        )

    items = list(transfer.items.select_related("source_blood_unit"))
    if not items:
        raise ValidationError({"items": "Cannot dispatch an empty blood transfer."})

    for item in items:
        unit = BloodUnit.objects.select_for_update().get(pk=item.source_blood_unit_id)
        if unit.status not in (BloodUnit.Status.AVAILABLE, BloodUnit.Status.RESERVED):
            raise ValidationError(
                {"source_blood_unit": f"Unit {unit.unit_number} is not available for transfer."}
            )
        unit.status = BloodUnit.Status.TRANSFERRED
        unit.save(update_fields=["status", "updated_at"])

        item.item_status = BloodTransferItem.ItemStatus.IN_TRANSIT
        item.save(update_fields=["item_status"])

    transfer.status = BloodTransfer.Status.DISPATCHED
    transfer.dispatched_at = timezone.now()
    transfer.save(update_fields=["status", "dispatched_at"])
    return transfer


@transaction.atomic
def receive_blood_transfer(*, transfer, received_by=None):
    """
    Complete receipt of a dispatched BloodTransfer at the receiving hospital,
    creating corresponding BloodUnit records in the receiving hospital's inventory.
    """
    if transfer.status != BloodTransfer.Status.DISPATCHED:
        raise ValidationError(
            {"status": f"Only dispatched transfers can be received (current: {transfer.status})."}
        )

    now = timezone.now()
    today = timezone.localdate()
    items = list(transfer.items.select_related("source_blood_unit", "blood_group"))
    created_units = []

    for item in items:
        if item.item_status == BloodTransferItem.ItemStatus.CANCELLED:
            continue
        item.item_status = BloodTransferItem.ItemStatus.RECEIVED
        item.save(update_fields=["item_status"])

        unit_status = (
            BloodUnit.Status.EXPIRED if item.expiry_date < today else BloodUnit.Status.AVAILABLE
        )
        new_unit_number = f"TRF-{item.source_unit_number}-{str(item.id)[:8]}"
        new_unit = BloodUnit.objects.create(
            hospital=transfer.receiving_hospital,
            blood_group=item.blood_group,
            source_transfer_item=item,
            unit_number=new_unit_number,
            component_type=item.component_type,
            source_type=BloodUnit.SourceType.TRANSFER,
            collected_at=item.source_collected_at,
            expiry_date=item.expiry_date,
            status=unit_status,
        )
        created_units.append(new_unit)

    transfer.status = BloodTransfer.Status.RECEIVED
    transfer.received_at = now
    if received_by is not None:
        transfer.received_by = received_by
    transfer.full_clean()
    transfer.save()
    return transfer, created_units
