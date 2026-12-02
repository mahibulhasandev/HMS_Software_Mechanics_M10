import uuid

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


phone_validator = RegexValidator(
    regex=r"^\+?[0-9]{7,20}$",
    message="Enter a valid phone number.",
)


# ==============================================================================
# 1. GLOBAL BLOOD GROUP LOOKUP
# ==============================================================================

class BloodGroup(models.Model):
    """Global blood group lookup table (e.g., A+, O-)."""

    class ABO(models.TextChoices):
        A = "A", "A"
        B = "B", "B"
        AB = "AB", "AB"
        O = "O", "O"

    class RhFactor(models.TextChoices):
        POSITIVE = "+", "Positive (+)"
        NEGATIVE = "-", "Negative (-)"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=5, unique=True)
    abo = models.CharField(max_length=2, choices=ABO.choices)
    rh_factor = models.CharField(max_length=1, choices=RhFactor.choices)

    class Meta:
        db_table = "blood_groups"
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(
                fields=["abo", "rh_factor"],
                name="uq_blood_group_abo_rh",
            ),
        ]

    def clean(self):
        expected = f"{self.abo}{self.rh_factor}"
        if self.code and self.abo and self.rh_factor and self.code != expected:
            raise ValidationError({"code": f"Code must match ABO + Rh ({expected})."})

    def __str__(self):
        return self.code


# ==============================================================================
# 2. HOSPITAL-PRIVATE BLOOD BANK MODELS
# ==============================================================================

class BloodDonor(models.Model):
    """Hospital-scoped blood donor registry."""

    class Gender(models.TextChoices):
        MALE = "male", "Male"
        FEMALE = "female", "Female"
        OTHER = "other", "Other"

    class EligibilityStatus(models.TextChoices):
        ELIGIBLE = "eligible", "Eligible"
        DEFERRED = "deferred", "Temporarily Deferred"
        PERMANENTLY_INELIGIBLE = "permanently_ineligible", "Permanently Ineligible"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="blood_donors",
    )
    blood_group = models.ForeignKey(
        BloodGroup,
        on_delete=models.PROTECT,
        related_name="donors",
    )
    donor_number = models.CharField(max_length=50)
    full_name = models.CharField(max_length=150)
    dob = models.DateField()
    gender = models.CharField(max_length=10, choices=Gender.choices)
    phone = models.CharField(max_length=20, validators=[phone_validator])
    last_donation_date = models.DateField(null=True, blank=True)
    eligibility_status = models.CharField(
        max_length=30,
        choices=EligibilityStatus.choices,
        default=EligibilityStatus.ELIGIBLE,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "blood_donors"
        ordering = ["full_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["hospital", "donor_number"],
                name="uq_blood_donor_hospital_number",
            ),
            models.UniqueConstraint(
                fields=["hospital", "id"],
                name="uq_blood_donor_hospital_id",
            ),
        ]
        indexes = [
            models.Index(fields=["hospital", "blood_group"], name="donor_hosp_group_idx"),
            models.Index(fields=["hospital", "phone"], name="donor_hosp_phone_idx"),
        ]

    def clean(self):
        today = timezone.localdate()
        if self.dob and self.dob > today:
            raise ValidationError({"dob": "Date of birth cannot be in the future."})
        if self.last_donation_date and self.last_donation_date > today:
            raise ValidationError(
                {"last_donation_date": "Last donation date cannot be in the future."}
            )

    def __str__(self):
        return f"{self.donor_number} - {self.full_name} ({self.blood_group})"


class BloodDonation(models.Model):
    """Records a blood donation event from a donor at a specific hospital."""

    class Status(models.TextChoices):
        COLLECTED = "collected", "Collected"
        PROCESSED = "processed", "Processed"
        DISCARDED = "discarded", "Discarded"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="blood_donations",
    )
    donor = models.ForeignKey(
        BloodDonor,
        on_delete=models.PROTECT,
        related_name="donations",
    )
    collected_by = models.ForeignKey(
        "core.Employee",
        on_delete=models.PROTECT,
        related_name="collected_blood_donations",
        null=True,
        blank=True,
    )
    donated_at = models.DateTimeField(default=timezone.now)
    volume_ml = models.PositiveIntegerField()
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.COLLECTED,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "blood_donations"
        ordering = ["-donated_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(volume_ml__gt=0),
                name="ck_blood_donation_positive_volume",
            ),
        ]
        indexes = [
            models.Index(fields=["hospital", "donated_at"], name="donation_hosp_date_idx"),
            models.Index(fields=["hospital", "status"], name="donation_hosp_status_idx"),
        ]

    def clean(self):
        errors = {}
        if self.donor_id and self.hospital_id and self.donor.hospital_id != self.hospital_id:
            errors["donor"] = "Donor must belong to the same hospital."
        if (
            self.collected_by_id
            and self.hospital_id
            and self.collected_by.hospital_id != self.hospital_id
        ):
            errors["collected_by"] = "Collecting staff must belong to the same hospital."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"Donation {self.id} ({self.volume_ml} ml)"


class BloodUnit(models.Model):
    """Inventory unit of blood or blood component belonging to a hospital."""

    class ComponentType(models.TextChoices):
        WHOLE_BLOOD = "whole_blood", "Whole Blood"
        RBC = "rbc", "Packed Red Blood Cells (RBC)"
        PLASMA = "plasma", "Fresh Frozen Plasma (FFP)"
        PLATELETS = "platelets", "Platelets"
        CRYOPRECIPITATE = "cryoprecipitate", "Cryoprecipitate"

    class SourceType(models.TextChoices):
        IN_HOUSE = "in_house", "In-House Donation"
        TRANSFER = "transfer", "Inter-Hospital Transfer"
        EXTERNAL = "external", "External Supplier"

    class Status(models.TextChoices):
        QUARANTINE = "quarantine", "Quarantine"
        AVAILABLE = "available", "Available"
        RESERVED = "reserved", "Reserved"
        ISSUED = "issued", "Issued"
        TRANSFERRED = "transferred", "Transferred"
        EXPIRED = "expired", "Expired"
        DISCARDED = "discarded", "Discarded"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="blood_units",
    )
    blood_group = models.ForeignKey(
        BloodGroup,
        on_delete=models.PROTECT,
        related_name="blood_units",
    )
    donation = models.ForeignKey(
        BloodDonation,
        on_delete=models.PROTECT,
        related_name="units",
        null=True,
        blank=True,
    )
    source_transfer_item = models.OneToOneField(
        "bloodbank.BloodTransferItem",
        on_delete=models.PROTECT,
        related_name="received_unit",
        null=True,
        blank=True,
    )
    unit_number = models.CharField(max_length=60)
    component_type = models.CharField(
        max_length=30,
        choices=ComponentType.choices,
        default=ComponentType.WHOLE_BLOOD,
        db_index=True,
    )
    source_type = models.CharField(
        max_length=20,
        choices=SourceType.choices,
        default=SourceType.IN_HOUSE,
    )
    collected_at = models.DateTimeField()
    expiry_date = models.DateField(db_index=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.QUARANTINE,
        db_index=True,
    )
    storage_location = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "blood_units"
        ordering = ["expiry_date", "unit_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["hospital", "unit_number"],
                name="uq_blood_unit_hospital_number",
            ),
            models.UniqueConstraint(
                fields=["hospital", "id"],
                name="uq_blood_unit_hospital_id",
            ),
        ]
        indexes = [
            models.Index(
                fields=["hospital", "blood_group", "component_type", "status"],
                name="unit_hosp_grp_comp_stat_idx",
            ),
            models.Index(fields=["hospital", "expiry_date"], name="unit_hosp_expiry_idx"),
        ]

    def clean(self):
        errors = {}
        if self.donation_id and self.hospital_id and self.donation.hospital_id != self.hospital_id:
            errors["donation"] = "Donation must belong to the same hospital."
        if (
            self.source_transfer_item_id
            and self.hospital_id
            and self.source_transfer_item.receiving_hospital_id != self.hospital_id
        ):
            errors["source_transfer_item"] = (
                "Source transfer item must target this hospital."
            )
        if self.collected_at and self.expiry_date and self.expiry_date < self.collected_at.date():
            errors["expiry_date"] = "Expiry date cannot be earlier than collection date."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.unit_number} ({self.blood_group} - {self.component_type})"


class BloodScreeningTest(models.Model):
    """Infectious disease screening tests performed on a blood unit."""

    class TestType(models.TextChoices):
        HIV = "hiv", "HIV"
        HBV = "hbv", "Hepatitis B (HBV)"
        HCV = "hcv", "Hepatitis C (HCV)"
        SYPHILIS = "syphilis", "Syphilis"
        MALARIA = "malaria", "Malaria"
        OTHER = "other", "Other"

    class Result(models.TextChoices):
        PENDING = "pending", "Pending"
        NEGATIVE = "negative", "Negative (Safe)"
        POSITIVE = "positive", "Positive (Reactive)"
        INCONCLUSIVE = "inconclusive", "Inconclusive"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="blood_screening_tests",
    )
    blood_unit = models.ForeignKey(
        BloodUnit,
        on_delete=models.PROTECT,
        related_name="screening_tests",
    )
    tested_by = models.ForeignKey(
        "core.Employee",
        on_delete=models.PROTECT,
        related_name="blood_screening_tests",
        null=True,
        blank=True,
    )
    test_type = models.CharField(max_length=30, choices=TestType.choices)
    result = models.CharField(
        max_length=20,
        choices=Result.choices,
        default=Result.PENDING,
        db_index=True,
    )
    tested_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "blood_screening_tests"
        ordering = ["-tested_at"]
        indexes = [
            models.Index(fields=["hospital", "blood_unit"], name="screen_hosp_unit_idx"),
            models.Index(fields=["hospital", "result"], name="screen_hosp_result_idx"),
        ]

    def clean(self):
        errors = {}
        if (
            self.blood_unit_id
            and self.hospital_id
            and self.blood_unit.hospital_id != self.hospital_id
        ):
            errors["blood_unit"] = "Blood unit must belong to the same hospital."
        if (
            self.tested_by_id
            and self.hospital_id
            and self.tested_by.hospital_id != self.hospital_id
        ):
            errors["tested_by"] = "Testing staff must belong to the same hospital."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.blood_unit.unit_number} - {self.test_type}: {self.result}"


class BloodRequest(models.Model):
    """
    Request for blood units, either internal (for a hospital patient) or
    broadcast to connected hospitals via the inter-hospital network.
    """

    class Urgency(models.TextChoices):
        ROUTINE = "routine", "Routine"
        URGENT = "urgent", "Urgent"
        EMERGENCY = "emergency", "Emergency"

    class Scope(models.TextChoices):
        INTERNAL = "internal", "Internal"
        NETWORK = "network", "Inter-Hospital Network"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PARTIALLY_FULFILLED = "partially_fulfilled", "Partially Fulfilled"
        FULFILLED = "fulfilled", "Fulfilled"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="blood_requests",
    )
    # Private to the requesting hospital; never exposed over network APIs.
    patient = models.ForeignKey(
        "patients.Patient",
        on_delete=models.PROTECT,
        related_name="blood_requests",
        null=True,
        blank=True,
    )
    requested_by_doctor = models.ForeignKey(
        "doctors.Doctor",
        on_delete=models.PROTECT,
        related_name="blood_requests",
        null=True,
        blank=True,
    )
    created_by = models.ForeignKey(
        "core.Employee",
        on_delete=models.PROTECT,
        related_name="created_blood_requests",
        null=True,
        blank=True,
    )
    urgency = models.CharField(
        max_length=20,
        choices=Urgency.choices,
        default=Urgency.ROUTINE,
        db_index=True,
    )
    needed_by = models.DateTimeField()
    scope = models.CharField(
        max_length=20,
        choices=Scope.choices,
        default=Scope.INTERNAL,
        db_index=True,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    clinical_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "blood_requests"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["hospital", "status"], name="breq_hosp_status_idx"),
            models.Index(fields=["hospital", "urgency"], name="breq_hosp_urgency_idx"),
        ]

    def clean(self):
        errors = {}
        if self.patient_id and self.hospital_id and self.patient.hospital_id != self.hospital_id:
            errors["patient"] = "Patient must belong to the same hospital."
        if (
            self.requested_by_doctor_id
            and self.hospital_id
            and self.requested_by_doctor.hospital_id != self.hospital_id
        ):
            errors["requested_by_doctor"] = "Doctor must belong to the same hospital."
        if (
            self.created_by_id
            and self.hospital_id
            and self.created_by.hospital_id != self.hospital_id
        ):
            errors["created_by"] = "Creator must belong to the same hospital."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"Request {self.id} ({self.urgency} - {self.status})"


class BloodRequestItem(models.Model):
    """Line item specifying blood group, component, and unit count for a BloodRequest."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="blood_request_items",
    )
    blood_request = models.ForeignKey(
        BloodRequest,
        on_delete=models.CASCADE,
        related_name="items",
    )
    blood_group = models.ForeignKey(
        BloodGroup,
        on_delete=models.PROTECT,
        related_name="request_items",
    )
    component_type = models.CharField(
        max_length=30,
        choices=BloodUnit.ComponentType.choices,
    )
    quantity_units = models.PositiveIntegerField()
    quantity_allocated = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "blood_request_items"
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity_units__gt=0),
                name="ck_breq_item_qty_positive",
            ),
            models.CheckConstraint(
                condition=Q(quantity_allocated__lte=F("quantity_units")),
                name="ck_breq_item_allocated_lte_qty",
            ),
        ]

    def clean(self):
        if (
            self.blood_request_id
            and self.hospital_id
            and self.blood_request.hospital_id != self.hospital_id
        ):
            raise ValidationError({"blood_request": "Blood request must belong to the same hospital."})

    def __str__(self):
        return f"{self.blood_group} {self.component_type} x{self.quantity_units}"


class CrossmatchTest(models.Model):
    """Compatibility test between a specific BloodUnit and a Patient prior to issue."""

    class Result(models.TextChoices):
        PENDING = "pending", "Pending"
        COMPATIBLE = "compatible", "Compatible"
        INCOMPATIBLE = "incompatible", "Incompatible"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="crossmatch_tests",
    )
    blood_unit = models.ForeignKey(
        BloodUnit,
        on_delete=models.PROTECT,
        related_name="crossmatch_tests",
    )
    patient = models.ForeignKey(
        "patients.Patient",
        on_delete=models.PROTECT,
        related_name="crossmatch_tests",
    )
    blood_request_item = models.ForeignKey(
        BloodRequestItem,
        on_delete=models.PROTECT,
        related_name="crossmatch_tests",
        null=True,
        blank=True,
    )
    tested_by = models.ForeignKey(
        "core.Employee",
        on_delete=models.PROTECT,
        related_name="crossmatch_tests",
        null=True,
        blank=True,
    )
    result = models.CharField(
        max_length=20,
        choices=Result.choices,
        default=Result.PENDING,
        db_index=True,
    )
    tested_at = models.DateTimeField(default=timezone.now)
    valid_until = models.DateTimeField()

    class Meta:
        db_table = "crossmatch_tests"
        ordering = ["-tested_at"]
        indexes = [
            models.Index(fields=["hospital", "patient"], name="crossmatch_hosp_patient_idx"),
            models.Index(fields=["hospital", "blood_unit"], name="crossmatch_hosp_unit_idx"),
        ]

    def clean(self):
        errors = {}
        if self.blood_unit_id and self.hospital_id and self.blood_unit.hospital_id != self.hospital_id:
            errors["blood_unit"] = "Blood unit must belong to the same hospital."
        if self.patient_id and self.hospital_id and self.patient.hospital_id != self.hospital_id:
            errors["patient"] = "Patient must belong to the same hospital."
        if (
            self.blood_request_item_id
            and self.hospital_id
            and self.blood_request_item.hospital_id != self.hospital_id
        ):
            errors["blood_request_item"] = "Blood request item must belong to the same hospital."
        if self.tested_by_id and self.hospital_id and self.tested_by.hospital_id != self.hospital_id:
            errors["tested_by"] = "Testing staff must belong to the same hospital."
        if self.tested_at and self.valid_until and self.valid_until <= self.tested_at:
            errors["valid_until"] = "Crossmatch expiry must be after tested_at."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"Crossmatch {self.blood_unit.unit_number} -> {self.patient} ({self.result})"


class BloodIssue(models.Model):
    """Records issuing a compatible BloodUnit to a Patient."""

    class Status(models.TextChoices):
        ISSUED = "issued", "Issued"
        TRANSFUSED = "transfused", "Transfused"
        RETURNED = "returned", "Returned"
        DISCARDED = "discarded", "Discarded"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="blood_issues",
    )
    blood_unit = models.ForeignKey(
        BloodUnit,
        on_delete=models.PROTECT,
        related_name="issues",
    )
    patient = models.ForeignKey(
        "patients.Patient",
        on_delete=models.PROTECT,
        related_name="blood_issues",
    )
    crossmatch_test = models.OneToOneField(
        CrossmatchTest,
        on_delete=models.PROTECT,
        related_name="blood_issue",
    )
    crossmatch_result = models.CharField(
        max_length=20,
        choices=CrossmatchTest.Result.choices,
        default=CrossmatchTest.Result.COMPATIBLE,
    )
    blood_request = models.ForeignKey(
        BloodRequest,
        on_delete=models.PROTECT,
        related_name="issues",
        null=True,
        blank=True,
    )
    issued_by = models.ForeignKey(
        "core.Employee",
        on_delete=models.PROTECT,
        related_name="issued_blood_units",
        null=True,
        blank=True,
    )
    issued_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ISSUED,
        db_index=True,
    )

    class Meta:
        db_table = "blood_issues"
        ordering = ["-issued_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(crossmatch_result=CrossmatchTest.Result.COMPATIBLE),
                name="ck_blood_issue_compatible_crossmatch",
            ),
        ]
        indexes = [
            models.Index(fields=["hospital", "patient"], name="issue_hosp_patient_idx"),
            models.Index(fields=["hospital", "status"], name="issue_hosp_status_idx"),
        ]

    def clean(self):
        errors = {}
        if self.blood_unit_id and self.hospital_id and self.blood_unit.hospital_id != self.hospital_id:
            errors["blood_unit"] = "Blood unit must belong to the same hospital."
        if self.patient_id and self.hospital_id and self.patient.hospital_id != self.hospital_id:
            errors["patient"] = "Patient must belong to the same hospital."
        if self.blood_request_id and self.hospital_id and self.blood_request.hospital_id != self.hospital_id:
            errors["blood_request"] = "Blood request must belong to the same hospital."
        if self.issued_by_id and self.hospital_id and self.issued_by.hospital_id != self.hospital_id:
            errors["issued_by"] = "Issuing staff must belong to the same hospital."

        if self.crossmatch_test_id:
            cm = self.crossmatch_test
            if cm.hospital_id != self.hospital_id:
                errors["crossmatch_test"] = "Crossmatch test must belong to the same hospital."
            if cm.blood_unit_id != self.blood_unit_id:
                errors["blood_unit"] = "Blood unit must match the crossmatch test."
            if cm.patient_id != self.patient_id:
                errors["patient"] = "Patient must match the crossmatch test."
            if cm.result != CrossmatchTest.Result.COMPATIBLE:
                errors["crossmatch_test"] = "Cannot issue blood without a compatible crossmatch."
            self.crossmatch_result = cm.result

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"Issue {self.blood_unit.unit_number} -> {self.patient} ({self.status})"


# ==============================================================================
# 3. INTER-HOSPITAL BLOOD NETWORK MODELS
# ==============================================================================

class HospitalConnection(models.Model):
    """Trust partnership between two hospitals for sharing blood inventory."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"
        REVOKED = "revoked", "Revoked"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    requester_hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="sent_hospital_connections",
    )
    receiver_hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="received_hospital_connections",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    requested_at = models.DateTimeField(default=timezone.now)
    responded_at = models.DateTimeField(null=True, blank=True)
    responded_by = models.ForeignKey(
        "core.Employee",
        on_delete=models.PROTECT,
        related_name="responded_hospital_connections",
        null=True,
        blank=True,
    )

    class Meta:
        db_table = "hospital_connections"
        ordering = ["-requested_at"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(requester_hospital=F("receiver_hospital")),
                name="ck_hosp_conn_distinct_hospitals",
            ),
            models.UniqueConstraint(
                fields=["requester_hospital", "receiver_hospital"],
                name="uq_hosp_conn_pair",
            ),
        ]

    def clean(self):
        errors = {}
        if self.requester_hospital_id and self.receiver_hospital_id:
            if self.requester_hospital_id == self.receiver_hospital_id:
                errors["receiver_hospital"] = "A hospital cannot connect to itself."
            reverse_exists = (
                HospitalConnection.objects.filter(
                    requester_hospital_id=self.receiver_hospital_id,
                    receiver_hospital_id=self.requester_hospital_id,
                )
                .exclude(pk=self.pk)
                .exists()
            )
            if reverse_exists:
                errors["receiver_hospital"] = (
                    "A connection between these two hospitals already exists."
                )
        if (
            self.responded_by_id
            and self.receiver_hospital_id
            and self.responded_by.hospital_id != self.receiver_hospital_id
        ):
            errors["responded_by"] = "Responder must belong to the receiving hospital."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.requester_hospital} <-> {self.receiver_hospital} ({self.status})"


class BloodRequestResponse(models.Model):
    """Response from a connected hospital offering to fulfill a network BloodRequest."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        PARTIALLY_ACCEPTED = "partially_accepted", "Partially Accepted"
        DECLINED = "declined", "Declined"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    requesting_hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="incoming_blood_responses",
    )
    blood_request = models.ForeignKey(
        BloodRequest,
        on_delete=models.PROTECT,
        related_name="network_responses",
    )
    responding_hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="outgoing_blood_responses",
    )
    connection = models.ForeignKey(
        HospitalConnection,
        on_delete=models.PROTECT,
        related_name="blood_request_responses",
    )
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    responded_by = models.ForeignKey(
        "core.Employee",
        on_delete=models.PROTECT,
        related_name="blood_request_responses",
        null=True,
        blank=True,
    )
    responded_at = models.DateTimeField(default=timezone.now)
    note = models.TextField(blank=True)

    class Meta:
        db_table = "blood_request_responses"
        ordering = ["-responded_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["blood_request", "responding_hospital"],
                name="uq_breq_resp_request_hospital",
            ),
            models.CheckConstraint(
                condition=~Q(requesting_hospital=F("responding_hospital")),
                name="ck_breq_resp_distinct_hospitals",
            ),
        ]

    def clean(self):
        errors = {}
        if (
            self.blood_request_id
            and self.requesting_hospital_id
            and self.blood_request.hospital_id != self.requesting_hospital_id
        ):
            errors["requesting_hospital"] = (
                "Requesting hospital must match the blood request's hospital."
            )
        if (
            self.responded_by_id
            and self.responding_hospital_id
            and self.responded_by.hospital_id != self.responding_hospital_id
        ):
            errors["responded_by"] = "Responder must belong to the responding hospital."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"Response by {self.responding_hospital} for {self.blood_request_id}"


class BloodRequestResponseItem(models.Model):
    """Line item specifying accepted unit quantity for a BloodRequestResponse."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    requesting_hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="blood_response_items",
    )
    response = models.ForeignKey(
        BloodRequestResponse,
        on_delete=models.CASCADE,
        related_name="items",
    )
    blood_request = models.ForeignKey(
        BloodRequest,
        on_delete=models.PROTECT,
        related_name="response_items",
    )
    blood_request_item = models.ForeignKey(
        BloodRequestItem,
        on_delete=models.PROTECT,
        related_name="response_items",
    )
    blood_group = models.ForeignKey(
        BloodGroup,
        on_delete=models.PROTECT,
        related_name="response_items",
    )
    component_type = models.CharField(
        max_length=30,
        choices=BloodUnit.ComponentType.choices,
    )
    quantity_accepted = models.PositiveIntegerField()

    class Meta:
        db_table = "blood_request_response_items"
        constraints = [
            models.UniqueConstraint(
                fields=["response", "blood_request_item"],
                name="uq_breq_resp_item_pair",
            ),
            models.CheckConstraint(
                condition=Q(quantity_accepted__gt=0),
                name="ck_breq_resp_item_qty_positive",
            ),
        ]

    def clean(self):
        errors = {}
        if self.response_id and self.blood_request_id:
            if self.response.blood_request_id != self.blood_request_id:
                errors["blood_request"] = "Blood request must match the parent response."
        if self.blood_request_item_id:
            item = self.blood_request_item
            if self.blood_request_id and item.blood_request_id != self.blood_request_id:
                errors["blood_request_item"] = "Request item does not belong to this blood request."
            if self.blood_group_id and item.blood_group_id != self.blood_group_id:
                errors["blood_group"] = "Blood group must match the requested item."
            if self.component_type and item.component_type != self.component_type:
                errors["component_type"] = "Component type must match the requested item."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.blood_group} {self.component_type} x{self.quantity_accepted}"


class BloodTransfer(models.Model):
    """Physical transfer shipment of blood units between two connected hospitals."""

    class Status(models.TextChoices):
        PREPARING = "preparing", "Preparing"
        DISPATCHED = "dispatched", "Dispatched"
        RECEIVED = "received", "Received"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request_response = models.OneToOneField(
        BloodRequestResponse,
        on_delete=models.PROTECT,
        related_name="transfer",
    )
    sending_hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="sent_blood_transfers",
    )
    receiving_hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="received_blood_transfers",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PREPARING,
        db_index=True,
    )
    dispatched_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    received_by = models.ForeignKey(
        "core.Employee",
        on_delete=models.PROTECT,
        related_name="received_blood_transfers",
        null=True,
        blank=True,
    )

    class Meta:
        db_table = "blood_transfers"
        ordering = ["-dispatched_at"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(sending_hospital=F("receiving_hospital")),
                name="ck_blood_transfer_distinct_hospitals",
            ),
        ]

    def clean(self):
        errors = {}
        if self.request_response_id:
            resp = self.request_response
            if self.sending_hospital_id and resp.responding_hospital_id != self.sending_hospital_id:
                errors["sending_hospital"] = "Sending hospital must match the responding hospital."
            if self.receiving_hospital_id and resp.requesting_hospital_id != self.receiving_hospital_id:
                errors["receiving_hospital"] = "Receiving hospital must match the requesting hospital."
        if (
            self.received_by_id
            and self.receiving_hospital_id
            and self.received_by.hospital_id != self.receiving_hospital_id
        ):
            errors["received_by"] = "Receiving staff must belong to the receiving hospital."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"Transfer {self.sending_hospital} -> {self.receiving_hospital} ({self.status})"


class BloodTransferItem(models.Model):
    """Individual blood unit included in an inter-hospital BloodTransfer."""

    class ItemStatus(models.TextChoices):
        PACKED = "packed", "Packed"
        IN_TRANSIT = "in_transit", "In Transit"
        RECEIVED = "received", "Received"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    blood_transfer = models.ForeignKey(
        BloodTransfer,
        on_delete=models.CASCADE,
        related_name="items",
    )
    request_response = models.ForeignKey(
        BloodRequestResponse,
        on_delete=models.PROTECT,
        related_name="transfer_items",
    )
    sending_hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="sent_blood_transfer_items",
    )
    receiving_hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="received_blood_transfer_items",
    )
    response_item = models.ForeignKey(
        BloodRequestResponseItem,
        on_delete=models.PROTECT,
        related_name="transfer_items",
    )
    source_blood_unit = models.ForeignKey(
        BloodUnit,
        on_delete=models.PROTECT,
        related_name="transfer_items",
    )
    blood_group = models.ForeignKey(
        BloodGroup,
        on_delete=models.PROTECT,
        related_name="transfer_items",
    )
    component_type = models.CharField(
        max_length=30,
        choices=BloodUnit.ComponentType.choices,
    )
    expiry_date = models.DateField()
    source_unit_number = models.CharField(max_length=60)
    source_collected_at = models.DateTimeField()
    item_status = models.CharField(
        max_length=20,
        choices=ItemStatus.choices,
        default=ItemStatus.PACKED,
        db_index=True,
    )

    class Meta:
        db_table = "blood_transfer_items"
        constraints = [
            models.UniqueConstraint(
                fields=["source_blood_unit"],
                condition=Q(item_status__in=["packed", "in_transit"]),
                name="uq_active_transfer_source_unit",
            ),
        ]

    def clean(self):
        errors = {}
        if self.source_blood_unit_id:
            unit = self.source_blood_unit
            if self.sending_hospital_id and unit.hospital_id != self.sending_hospital_id:
                errors["source_blood_unit"] = "Source unit must belong to the sending hospital."
            if self.blood_group_id and unit.blood_group_id != self.blood_group_id:
                errors["blood_group"] = "Blood group must match the source unit."
            if self.component_type and unit.component_type != self.component_type:
                errors["component_type"] = "Component type must match the source unit."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"TransferItem {self.source_unit_number} ({self.item_status})"
