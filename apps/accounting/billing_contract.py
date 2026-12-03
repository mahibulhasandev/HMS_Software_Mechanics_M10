"""Internal billing snapshot contract; NOT a source verifier or public API."""
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID


@dataclass(frozen=True, slots=True)
class BillingSourceSnapshot:
    source_kind: str
    source_id: UUID
    hospital_id: UUID
    patient_id: UUID
    patient_visit_id: UUID | None
    department_id: UUID
    description: str
    quantity: int
    unit_price: Decimal
