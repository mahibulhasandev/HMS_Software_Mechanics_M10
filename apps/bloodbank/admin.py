from django.contrib import admin
from django.db.models import Q

from .models import (
    BloodDonation,
    BloodDonor,
    BloodGroup,
    BloodIssue,
    BloodRequest,
    BloodRequestItem,
    BloodRequestResponse,
    BloodRequestResponseItem,
    BloodScreeningTest,
    BloodTransfer,
    BloodTransferItem,
    BloodUnit,
    CrossmatchTest,
    HospitalConnection,
)


def _user_hospital_ids(request):
    from apps.core.models import ApprovalStatus, Employee, EmploymentStatus

    return Employee.objects.filter(
        user=request.user,
        approval_status=ApprovalStatus.APPROVED,
        employment_status=EmploymentStatus.ACTIVE,
    ).values_list("hospital_id", flat=True)


class HospitalScopedAdminMixin:
    """Restricts Django Admin queryset to hospitals where the user is active staff."""

    hospital_lookup = "hospital_id__in"

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        return qs.filter(**{self.hospital_lookup: _user_hospital_ids(request)})


@admin.register(BloodGroup)
class BloodGroupAdmin(admin.ModelAdmin):
    list_display = ("code", "abo", "rh_factor")
    search_fields = ("code",)
    list_filter = ("abo", "rh_factor")


@admin.register(BloodDonor)
class BloodDonorAdmin(HospitalScopedAdminMixin, admin.ModelAdmin):
    list_display = (
        "donor_number",
        "full_name",
        "blood_group",
        "phone",
        "eligibility_status",
        "hospital",
    )
    list_filter = ("eligibility_status", "blood_group", "gender", "hospital")
    search_fields = ("donor_number", "full_name", "phone")


@admin.register(BloodDonation)
class BloodDonationAdmin(HospitalScopedAdminMixin, admin.ModelAdmin):
    list_display = ("id", "donor", "volume_ml", "status", "donated_at", "hospital")
    list_filter = ("status", "hospital")
    search_fields = ("donor__donor_number", "donor__full_name")


@admin.register(BloodUnit)
class BloodUnitAdmin(HospitalScopedAdminMixin, admin.ModelAdmin):
    list_display = (
        "unit_number",
        "blood_group",
        "component_type",
        "source_type",
        "status",
        "expiry_date",
        "hospital",
    )
    list_filter = ("status", "component_type", "source_type", "blood_group", "hospital")
    search_fields = ("unit_number", "storage_location")


@admin.register(BloodScreeningTest)
class BloodScreeningTestAdmin(HospitalScopedAdminMixin, admin.ModelAdmin):
    list_display = ("blood_unit", "test_type", "result", "tested_at", "hospital")
    list_filter = ("test_type", "result", "hospital")
    search_fields = ("blood_unit__unit_number",)


@admin.register(BloodRequest)
class BloodRequestAdmin(HospitalScopedAdminMixin, admin.ModelAdmin):
    list_display = ("id", "hospital", "urgency", "scope", "status", "needed_by")
    list_filter = ("status", "urgency", "scope", "hospital")
    search_fields = ("id", "clinical_reason")


@admin.register(BloodRequestItem)
class BloodRequestItemAdmin(HospitalScopedAdminMixin, admin.ModelAdmin):
    list_display = (
        "blood_request",
        "blood_group",
        "component_type",
        "quantity_units",
        "quantity_allocated",
        "hospital",
    )
    list_filter = ("component_type", "blood_group", "hospital")


@admin.register(CrossmatchTest)
class CrossmatchTestAdmin(HospitalScopedAdminMixin, admin.ModelAdmin):
    list_display = ("blood_unit", "patient", "result", "tested_at", "valid_until", "hospital")
    list_filter = ("result", "hospital")
    search_fields = ("blood_unit__unit_number", "patient__patient_number", "patient__first_name")


@admin.register(BloodIssue)
class BloodIssueAdmin(HospitalScopedAdminMixin, admin.ModelAdmin):
    list_display = ("blood_unit", "patient", "status", "issued_at", "hospital")
    list_filter = ("status", "hospital")
    search_fields = ("blood_unit__unit_number", "patient__patient_number")


@admin.register(HospitalConnection)
class HospitalConnectionAdmin(admin.ModelAdmin):
    list_display = ("requester_hospital", "receiver_hospital", "status", "requested_at")
    list_filter = ("status",)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        hids = _user_hospital_ids(request)
        return qs.filter(Q(requester_hospital_id__in=hids) | Q(receiver_hospital_id__in=hids))


@admin.register(BloodRequestResponse)
class BloodRequestResponseAdmin(admin.ModelAdmin):
    list_display = (
        "blood_request",
        "requesting_hospital",
        "responding_hospital",
        "status",
        "responded_at",
    )
    list_filter = ("status",)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        hids = _user_hospital_ids(request)
        return qs.filter(Q(requesting_hospital_id__in=hids) | Q(responding_hospital_id__in=hids))


@admin.register(BloodRequestResponseItem)
class BloodRequestResponseItemAdmin(admin.ModelAdmin):
    list_display = ("response", "blood_group", "component_type", "quantity_accepted")
    list_filter = ("component_type", "blood_group")


@admin.register(BloodTransfer)
class BloodTransferAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "sending_hospital",
        "receiving_hospital",
        "status",
        "dispatched_at",
        "received_at",
    )
    list_filter = ("status",)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        hids = _user_hospital_ids(request)
        return qs.filter(Q(sending_hospital_id__in=hids) | Q(receiving_hospital_id__in=hids))


@admin.register(BloodTransferItem)
class BloodTransferItemAdmin(admin.ModelAdmin):
    list_display = (
        "source_unit_number",
        "blood_group",
        "component_type",
        "item_status",
        "sending_hospital",
        "receiving_hospital",
    )
    list_filter = ("item_status", "component_type", "blood_group")
