from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.patients.models import Patient, PatientVisitSequence


def resolve_hospital_local_date(hospital, dt: datetime | None = None) -> date:
    """
    Resolve the hospital-local calendar date using Hospital.timezone when valid,
    falling back to Django's configured timezone.
    """
    target_dt = dt or timezone.now()
    tz_name = getattr(hospital, "timezone", None)
    if tz_name:
        try:
            tz = ZoneInfo(str(tz_name).strip())
            return timezone.localtime(target_dt, tz).date()
        except (ZoneInfoNotFoundError, ValueError, TypeError):
            pass
    return timezone.localdate(target_dt)


def generate_patient_number(hospital_id, reg_date: date | None = None) -> str:
    """
    Generate a concurrency-safe, hospital-specific patient_number
    (e.g. PAT-20261223-0001).

    Must be called inside an active transaction.atomic() block. Uses a
    transaction-scoped PostgreSQL advisory lock keyed by (hospital_id, date)
    to prevent duplicate number races without requiring schema changes.
    """
    seq_date = reg_date or timezone.localdate()
    prefix = f"PAT-{seq_date:%Y%m%d}-"

    if connection.vendor == "postgresql":
        lock_key = f"patient_number:{hospital_id}:{seq_date:%Y%m%d}"
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [lock_key])

    existing_numbers = Patient.objects.filter(
        hospital_id=hospital_id,
        patient_number__startswith=prefix,
    ).values_list("patient_number", flat=True)

    max_seq = 0
    for num in existing_numbers:
        suffix = num[len(prefix):]
        if suffix.isdigit():
            max_seq = max(max_seq, int(suffix))

    next_seq = max_seq + 1
    candidate = f"{prefix}{next_seq:04d}"
    while Patient.objects.filter(hospital_id=hospital_id, patient_number=candidate).exists():
        next_seq += 1
        candidate = f"{prefix}{next_seq:04d}"
    return candidate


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
