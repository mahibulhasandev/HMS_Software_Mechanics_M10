from contextlib import contextmanager
import uuid

from django.db import connection
from rest_framework.exceptions import ValidationError


def normalize_hospital_uuid(hospital_id) -> str:
    """Validates and normalizes a hospital UUID string; fails closed on missing/invalid input."""
    if not hospital_id:
        raise ValidationError({"hospital_id": "Hospital tenant context is required for Accounting operations."})
    try:
        return str(uuid.UUID(str(hospital_id)))
    except (ValueError, TypeError, AttributeError):
        raise ValidationError({"hospital_id": "Invalid hospital tenant UUID."})


@contextmanager
def accounting_rls_context(hospital_id):
    """
    Executes Accounting ORM/SQL operations inside an active transaction.atomic() block
    under the non-superuser PostgreSQL role `hms_app` with transaction-local
    `app.hospital_id` set via `SET LOCAL` / `set_config(..., is_local=true)`.

    Guarantees:
    - Fails closed if called outside `transaction.atomic()`.
    - Fails closed if `hospital_id` is missing or not a valid UUID.
    - Rejects nested context switching to a different hospital.
    - Automatically resets role and `app.hospital_id` on exit (and at transaction end).
    """
    if not connection.in_atomic_block:
        raise ValidationError("Accounting RLS context requires an active transaction.atomic() block.")

    normalized_id = normalize_hospital_uuid(hospital_id)

    with connection.cursor() as cursor:
        cursor.execute("SELECT current_user, NULLIF(current_setting('app.hospital_id', true), '')")
        current_role, current_tenant = cursor.fetchone()

    # Nested same-tenant call: preserve outer context without resetting prematurely
    if current_role == "hms_app" and current_tenant:
        if current_tenant != normalized_id:
            raise ValidationError("Nested accounting RLS tenant context mismatch.")
        yield normalized_id
        return

    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL ROLE hms_app")
        cursor.execute("SELECT set_config('app.hospital_id', %s, true)", [normalized_id])
    try:
        yield normalized_id
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config('app.hospital_id', '', true)")
            cursor.execute("RESET ROLE")
