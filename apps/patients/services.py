from datetime import date
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.patients.models import PatientVisitSequence


def generate_visit_number(hospital_id, visit_date: date | None = None) -> str:
    """
    Generate a concurrency-safe, hospital-specific, date-wise visit_number
    (e.g. VIS-20261201-0001).

    Must be called inside an active transaction.atomic() block so the row-level
    lock (select_for_update) is held until the PatientVisit row is committed.
    Uses an inner savepoint when creating the first sequence row for a hospital/date
    so concurrent first-of-day requests recover cleanly from UniqueConstraint races.
    """
    seq_date = visit_date or timezone.localdate()

    seq = (
        PatientVisitSequence.objects.select_for_update()
        .filter(hospital_id=hospital_id, sequence_date=seq_date)
        .first()
    )

    if seq is None:
        try:
            with transaction.atomic():
                seq = PatientVisitSequence.objects.create(
                    hospital_id=hospital_id,
                    sequence_date=seq_date,
                    last_number=0,
                )
        except IntegrityError:
            pass

        seq = PatientVisitSequence.objects.select_for_update().get(
            hospital_id=hospital_id,
            sequence_date=seq_date,
        )

    seq.last_number += 1
    seq.save(update_fields=["last_number", "updated_at"])

    return f"VIS-{seq_date:%Y%m%d}-{seq.last_number:04d}"
