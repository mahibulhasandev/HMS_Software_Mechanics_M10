import hashlib
import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.patients.models import PatientVisit


class TestCategory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital_id = models.UUIDField(db_index=True)
    name = models.TextField()
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "test_categories"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["hospital_id", "name"],
                name="uq_test_categories_hospital_name",
            )
        ]

    def __str__(self):
        return self.name


class DiagnosticTest(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital_id = models.UUIDField(db_index=True)
    category = models.ForeignKey(
        TestCategory,
        on_delete=models.PROTECT,
        related_name="diagnostic_tests",
    )
    test_code = models.TextField()
    name = models.TextField()
    price = models.DecimalField(max_digits=12, decimal_places=2)
    sample_type = models.TextField()
    turnaround_hours = models.IntegerField()
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "diagnostic_tests"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["hospital_id", "test_code"],
                name="uq_diagnostic_tests_hospital_code",
            ),
        ]

    def clean(self):
        if self.category_id and self.hospital_id:
            if self.category.hospital_id != self.hospital_id:
                raise ValidationError({
                    "category": "Category must belong to the same hospital."
                })

    def __str__(self):
        return f"{self.test_code} - {self.name}"


class TestOrder(models.Model):
    class SourceType(models.TextChoices):
        INTERNAL_PRESCRIPTION = "internal_prescription", "Internal Prescription"
        EXTERNAL_PRESCRIPTION = "external_prescription", "External Prescription"
        SELF_REQUEST = "self_request", "Self Request"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SAMPLE_COLLECTED = "sample_collected", "Sample Collected"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital_id = models.UUIDField(db_index=True)

    # Nullable only to preserve any legacy TestOrder rows during migration.
    # New API-created orders must supply patient and source_type.
    patient = models.ForeignKey(
        "patients.Patient",
        on_delete=models.PROTECT,
        related_name="diagnostic_orders",
        null=True,
        blank=True,
    )
    patient_visit = models.ForeignKey(
        "patients.PatientVisit",
        on_delete=models.PROTECT,
        related_name="diagnostic_orders",
        null=True,
        blank=True,
    )
    source_type = models.CharField(
        max_length=32,
        choices=SourceType.choices,
        null=True,
        blank=True,
        db_index=True,
    )
    internal_prescription = models.ForeignKey(
        "clinic.Prescription",
        on_delete=models.PROTECT,
        related_name="diagnostic_orders",
        null=True,
        blank=True,
    )

    # Details and file reference for a prescription issued outside this hospital.
    external_doctor_name = models.CharField(max_length=180, blank=True)
    external_hospital_name = models.CharField(max_length=180, blank=True)
    external_prescription_reference = models.CharField(max_length=120, blank=True)
    external_prescription_file_url = models.TextField(blank=True)

    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    created_by_hospital_user_id = models.UUIDField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "test_orders"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["hospital_id", "status"], name="diag_order_hosp_status_idx"),
            models.Index(fields=["hospital_id", "patient"], name="diag_order_hosp_patient_idx"),
            models.Index(fields=["hospital_id", "created_at"], name="diag_order_hosp_created_idx"),
        ]

    def clean(self):
        errors = {}
        if not self.source_type:
            errors["source_type"] = "Order source is required."
        if self.patient_id and self.patient.hospital_id != self.hospital_id:
            errors["patient"] = "Patient must belong to the same hospital."
        if self.patient_visit_id:
            if self.patient_visit.hospital_id != self.hospital_id:
                errors["patient_visit"] = "Visit must belong to the same hospital."
            elif self.patient_id and self.patient_visit.patient_id != self.patient_id:
                errors["patient_visit"] = "Visit must belong to the selected patient."
            elif self._state.adding and self.patient_visit.status in (
                PatientVisit.Status.COMPLETED,
                PatientVisit.Status.CANCELLED,
            ):
                errors["patient_visit"] = (
                    f"Cannot create a diagnostic test order for a {self.patient_visit.status} patient visit."
                )

        if self.source_type == self.SourceType.INTERNAL_PRESCRIPTION:
            if not self.internal_prescription_id:
                errors["internal_prescription"] = (
                    "An internal prescription is required for this source type."
                )
            elif self.internal_prescription.hospital_id != self.hospital_id:
                errors["internal_prescription"] = (
                    "Prescription must belong to the same hospital."
                )
            else:
                consultation = getattr(self.internal_prescription, "consultation", None)
                visit = getattr(consultation, "patient_visit", None) if consultation else None
                if not visit:
                    errors["internal_prescription"] = (
                        "Prescription is not linked to a valid patient visit."
                    )
                else:
                    if visit.hospital_id != self.hospital_id:
                        errors["internal_prescription"] = (
                            "Prescription visit belongs to another hospital."
                        )
                    if self.patient_id and visit.patient_id != self.patient_id:
                        errors["patient"] = "Prescription belongs to another patient."
                    if self.patient_visit_id and visit.id != self.patient_visit_id:
                        errors["patient_visit"] = "Prescription belongs to another visit."
        elif self.source_type in (
            self.SourceType.EXTERNAL_PRESCRIPTION,
            self.SourceType.SELF_REQUEST,
        ) and self.internal_prescription_id:
            errors["internal_prescription"] = (
                "Internal prescription is only allowed for internal prescription orders."
            )

        if self.source_type == self.SourceType.EXTERNAL_PRESCRIPTION:
            if not any((
                self.external_doctor_name,
                self.external_hospital_name,
                self.external_prescription_reference,
                self.external_prescription_file_url,
            )):
                errors["external_prescription_reference"] = (
                    "Provide at least one detail about the external prescription."
                )
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return str(self.id)


class TestOrderItem(models.Model):
    class Status(models.TextChoices):
        ORDERED = "ordered", "Ordered"
        SAMPLE_COLLECTED = "sample_collected", "Sample Collected"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital_id = models.UUIDField(db_index=True)
    test_order = models.ForeignKey(
        TestOrder,
        on_delete=models.CASCADE,
        related_name="items",
    )
    diagnostic_test = models.ForeignKey(
        DiagnosticTest,
        on_delete=models.PROTECT,
        related_name="order_items",
        null=True,
        blank=True,
    )
    manual_test_name = models.CharField(max_length=200, blank=True)
    manual_test_details = models.TextField(blank=True)
    processed_by_hospital_user_id = models.UUIDField(
        null=True, blank=True, db_index=True
    )
    price_at_order = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.ORDERED,
        db_index=True,
    )
    sample_collected_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "test_order_items"
        indexes = [
            models.Index(fields=["hospital_id", "status"], name="diag_item_hosp_status_idx"),
        ]
    def clean(self):
        errors = {}
        if bool(self.diagnostic_test_id) == bool(self.manual_test_name.strip()):
            errors["diagnostic_test"] = (
                "Provide either a catalog diagnostic test or a manual test name, not both."
            )
        if self.diagnostic_test_id and self.manual_test_details.strip():
            errors["manual_test_details"] = (
                "Manual test details cannot be combined with a catalog diagnostic test."
            )
        if self.test_order_id and self.test_order.hospital_id != self.hospital_id:
            errors["test_order"] = "Test order must belong to the same hospital."
        if self.diagnostic_test_id and self.diagnostic_test.hospital_id != self.hospital_id:
            errors["diagnostic_test"] = "Diagnostic test must belong to the same hospital."
        if self.pk:
            orig = type(self).objects.filter(pk=self.pk).values_list("test_order_id", flat=True).first()
            if orig and orig != self.test_order_id:
                errors["test_order"] = "An order item cannot be moved to another test order."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.id} - {self.status}"


class TestResult(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital_id = models.UUIDField(db_index=True)
    test_order_item = models.ForeignKey(
        TestOrderItem,
        on_delete=models.CASCADE,
        related_name="results",
    )
    entered_by_hospital_user_id = models.UUIDField(null=True, blank=True, db_index=True)
    parameter_name = models.TextField()
    result_value = models.TextField()
    unit = models.TextField(blank=True)
    reference_range = models.TextField(blank=True)
    flag = models.TextField(blank=True)

    class Meta:
        db_table = "test_results"
        indexes = [
            models.Index(fields=["hospital_id", "test_order_item"], name="diag_result_hosp_item_idx"),
        ]

    def clean(self):
        if self.test_order_item_id and self.test_order_item.hospital_id != self.hospital_id:
            raise ValidationError({
                "test_order_item": "Test order item must belong to the same hospital."
            })

    def __str__(self):
        return f"{self.parameter_name}: {self.result_value}"


class DiagnosticReport(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        READY_FOR_VERIFICATION = "ready_for_verification", "Ready for Verification"
        VERIFIED = "verified", "Verified"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital_id = models.UUIDField(db_index=True)
    test_order = models.OneToOneField(
        TestOrder,
        on_delete=models.CASCADE,
        related_name="diagnostic_report",
    )
    verified_by_hospital_user_id = models.UUIDField(
        null=True, blank=True, db_index=True
    )
    report_number = models.TextField()
    summary = models.TextField(blank=True)
    status = models.CharField(
        max_length=32,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    released_at = models.DateTimeField(null=True, blank=True, db_index=True)
    rejection_reason = models.TextField(blank=True)
    rejected_by_hospital_user_id = models.UUIDField(null=True, blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)
    file_url = models.TextField(blank=True)

    class Meta:
        db_table = "diagnostic_reports"
        indexes = [
            models.Index(fields=["hospital_id", "status"], name="diag_report_hosp_status_idx"),
        ]

    def clean(self):
        if self.test_order_id and self.test_order.hospital_id != self.hospital_id:
            raise ValidationError({
                "test_order": "Test order must belong to the same hospital."
            })
        if self.status == self.Status.VERIFIED and not self.verified_at:
            raise ValidationError({"verified_at": "Verified reports require verified_at."})

    @property
    def is_released(self):
        return self.released_at is not None

    def __str__(self):
        return self.report_number


class ReportAccessToken(models.Model):
    """
    Hashed bearer token for a patient to open a released report on a phone.
    The raw token is returned only at creation time and is never stored.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital_id = models.UUIDField(db_index=True)
    report = models.ForeignKey(
        DiagnosticReport,
        on_delete=models.CASCADE,
        related_name="access_tokens",
    )
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField(db_index=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_by_hospital_user_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "diagnostic_report_access_tokens"
        indexes = [
            models.Index(fields=["hospital_id", "report"], name="diag_token_hosp_report_idx"),
        ]

    def clean(self):
        if self.report_id and self.report.hospital_id != self.hospital_id:
            raise ValidationError({"report": "Report must belong to the same hospital."})

    def is_valid(self):
        return (
            self.revoked_at is None
            and self.expires_at > timezone.now()
            and self.report.released_at is not None
        )

    @staticmethod
    def hash_token(raw_token):
        return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class ReportDelivery(models.Model):
    class Method(models.TextChoices):
        DIGITAL = "digital", "Digital"
        PRINTED = "printed", "Printed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital_id = models.UUIDField(db_index=True)
    report = models.ForeignKey(
        DiagnosticReport,
        on_delete=models.PROTECT,
        related_name="deliveries",
    )
    method = models.CharField(max_length=12, choices=Method.choices)
    delivered_to = models.CharField(max_length=180, blank=True)
    delivered_by_hospital_user_id = models.UUIDField(null=True, blank=True)
    delivered_at = models.DateTimeField(default=timezone.now)
    notes = models.TextField(blank=True)

    class Meta:
        db_table = "diagnostic_report_deliveries"
        indexes = [
            models.Index(fields=["hospital_id", "report"], name="diag_delivery_hosp_report_idx"),
            models.Index(fields=["hospital_id", "method"], name="diag_delivery_hosp_method_idx"),
        ]

    def clean(self):
        if self.report_id and self.report.hospital_id != self.hospital_id:
            raise ValidationError({"report": "Report must belong to the same hospital."})
        if self.report_id and not self.report.released_at:
            raise ValidationError("A report cannot be delivered before it is released.")
