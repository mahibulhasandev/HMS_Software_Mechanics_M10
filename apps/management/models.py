
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class AssetCategory(models.Model):
    """Categories used to classify hospital assets."""

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="management_asset_categories",
    )

    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "management_asset_categories"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["hospital", "name"],
                name="uq_mgmt_asset_category_hospital_name",
            ),
        ]

    def __str__(self):
        return self.name


class Asset(models.Model):
    """Physical assets owned or managed by a hospital."""

    class Status(models.TextChoices):
        AVAILABLE = "available", "Available"
        ALLOCATED = "allocated", "Allocated"
        UNDER_MAINTENANCE = "under_maintenance", "Under Maintenance"
        RETIRED = "retired", "Retired"

    class Condition(models.TextChoices):
        NEW = "new", "New"
        GOOD = "good", "Good"
        FAIR = "fair", "Fair"
        POOR = "poor", "Poor"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="management_assets",
    )

    category = models.ForeignKey(
        AssetCategory,
        on_delete=models.PROTECT,
        related_name="assets",
    )

    name = models.CharField(max_length=150)
    asset_code = models.CharField(max_length=100)
    description = models.TextField(blank=True)

    serial_number = models.CharField(max_length=150, blank=True)
    purchase_date = models.DateField(null=True, blank=True)
    purchase_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )

    condition = models.CharField(
        max_length=20,
        choices=Condition.choices,
        default=Condition.NEW,
    )

    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.AVAILABLE,
        db_index=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "management_assets"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["hospital", "asset_code"],
                name="uq_mgmt_asset_hospital_code",
            ),
        ]
        indexes = [
            models.Index(
                fields=["hospital", "status"],
                name="mgmt_asset_hosp_status_idx",
            ),
        ]

    def clean(self):
        if (
            self.category_id
            and self.hospital_id
            and self.category.hospital_id != self.hospital_id
        ):
            raise ValidationError({
                "category": "Asset category must belong to the same hospital."
            })

    def __str__(self):
        return f"{self.asset_code} - {self.name}"


class AssetAllocation(models.Model):
    """Tracks assignment of an asset to an employee or department."""

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="management_asset_allocations",
    )

    asset = models.ForeignKey(
        Asset,
        on_delete=models.PROTECT,
        related_name="allocations",
    )

    employee = models.ForeignKey(
        "core.Employee",
        on_delete=models.PROTECT,
        related_name="management_asset_allocations",
        null=True,
        blank=True,
    )

    department = models.ForeignKey(
        "core.Department",
        on_delete=models.PROTECT,
        related_name="management_asset_allocations",
        null=True,
        blank=True,
    )

    allocated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="management_allocations_created",
    )

    allocated_at = models.DateTimeField(auto_now_add=True)
    returned_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        db_table = "management_asset_allocations"
        ordering = ["-allocated_at"]
        indexes = [
            models.Index(
                fields=["hospital", "allocated_at"],
                name="mgmt_alloc_hosp_date_idx",
            ),
        ]

    def clean(self):
        errors = {}

        if bool(self.employee_id) == bool(self.department_id):
            errors["employee"] = (
                "Select exactly one employee or department."
            )

        if self.asset_id and self.hospital_id:
            if self.asset.hospital_id != self.hospital_id:
                errors["asset"] = "Asset must belong to the same hospital."

        if self.employee_id and self.hospital_id:
            if self.employee.hospital_id != self.hospital_id:
                errors["employee"] = (
                    "Employee must belong to the same hospital."
                )

        if self.department_id and self.hospital_id:
            if self.department.hospital_id != self.hospital_id:
                errors["department"] = (
                    "Department must belong to the same hospital."
                )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"Allocation: {self.asset.name}"
