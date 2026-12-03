from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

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


class CleanModelSerializer(serializers.ModelSerializer):
    """Runs Django model.full_clean() during DRF validation."""

    def validate(self, attrs):
        attrs = super().validate(attrs)
        instance = self.instance
        if instance is None:
            candidate = self.Meta.model(**attrs)
        else:
            candidate = self.Meta.model(
                **{
                    field.name: getattr(instance, field.name)
                    for field in self.Meta.model._meta.fields
                }
            )
            for key, val in attrs.items():
                setattr(candidate, key, val)

        try:
            candidate.full_clean()
        except DjangoValidationError as exc:
            if hasattr(exc, "message_dict"):
                raise serializers.ValidationError(exc.message_dict)
            raise serializers.ValidationError({"non_field_errors": exc.messages})

        return attrs


class BloodGroupSerializer(CleanModelSerializer):
    class Meta:
        model = BloodGroup
        fields = ["id", "code", "abo", "rh_factor"]
        read_only_fields = ["id"]


class BloodDonorSerializer(CleanModelSerializer):
    blood_group_code = serializers.CharField(source="blood_group.code", read_only=True)

    class Meta:
        model = BloodDonor
        fields = [
            "id",
            "hospital",
            "blood_group",
            "blood_group_code",
            "donor_number",
            "full_name",
            "dob",
            "gender",
            "phone",
            "last_donation_date",
            "eligibility_status",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class BloodDonationSerializer(CleanModelSerializer):
    donor_name = serializers.CharField(source="donor.full_name", read_only=True)

    class Meta:
        model = BloodDonation
        fields = [
            "id",
            "hospital",
            "donor",
            "donor_name",
            "collected_by",
            "donated_at",
            "volume_ml",
            "status",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class BloodUnitSerializer(CleanModelSerializer):
    blood_group_code = serializers.CharField(source="blood_group.code", read_only=True)

    class Meta:
        model = BloodUnit
        fields = [
            "id",
            "hospital",
            "blood_group",
            "blood_group_code",
            "donation",
            "source_transfer_item",
            "unit_number",
            "component_type",
            "source_type",
            "collected_at",
            "expiry_date",
            "status",
            "storage_location",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class BloodScreeningTestSerializer(CleanModelSerializer):
    class Meta:
        model = BloodScreeningTest
        fields = [
            "id",
            "hospital",
            "blood_unit",
            "tested_by",
            "test_type",
            "result",
            "tested_at",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class BloodRequestItemSerializer(CleanModelSerializer):
    blood_group_code = serializers.CharField(source="blood_group.code", read_only=True)

    class Meta:
        model = BloodRequestItem
        fields = [
            "id",
            "hospital",
            "blood_request",
            "blood_group",
            "blood_group_code",
            "component_type",
            "quantity_units",
            "quantity_allocated",
        ]
        read_only_fields = ["id"]


class BloodRequestSerializer(CleanModelSerializer):
    items = BloodRequestItemSerializer(many=True, read_only=True)

    class Meta:
        model = BloodRequest
        fields = [
            "id",
            "hospital",
            "patient",
            "requested_by_doctor",
            "created_by",
            "urgency",
            "needed_by",
            "scope",
            "status",
            "clinical_reason",
            "items",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class CrossmatchTestSerializer(CleanModelSerializer):
    class Meta:
        model = CrossmatchTest
        fields = [
            "id",
            "hospital",
            "blood_unit",
            "patient",
            "blood_request_item",
            "tested_by",
            "result",
            "tested_at",
            "valid_until",
        ]
        read_only_fields = ["id"]


class BloodIssueSerializer(CleanModelSerializer):
    class Meta:
        model = BloodIssue
        fields = [
            "id",
            "hospital",
            "blood_unit",
            "patient",
            "crossmatch_test",
            "crossmatch_result",
            "blood_request",
            "issued_by",
            "issued_at",
            "status",
        ]
        read_only_fields = ["id", "crossmatch_result"]


class HospitalConnectionSerializer(CleanModelSerializer):
    class Meta:
        model = HospitalConnection
        fields = [
            "id",
            "requester_hospital",
            "receiver_hospital",
            "status",
            "requested_at",
            "responded_at",
            "responded_by",
        ]
        read_only_fields = ["id", "requested_at", "responded_at"]


class BloodRequestResponseItemSerializer(CleanModelSerializer):
    class Meta:
        model = BloodRequestResponseItem
        fields = [
            "id",
            "requesting_hospital",
            "response",
            "blood_request",
            "blood_request_item",
            "blood_group",
            "component_type",
            "quantity_accepted",
        ]
        read_only_fields = ["id"]


class BloodRequestResponseSerializer(CleanModelSerializer):
    items = BloodRequestResponseItemSerializer(many=True, read_only=True)

    class Meta:
        model = BloodRequestResponse
        fields = [
            "id",
            "requesting_hospital",
            "blood_request",
            "responding_hospital",
            "connection",
            "status",
            "responded_by",
            "responded_at",
            "note",
            "items",
        ]
        read_only_fields = ["id", "responded_at"]


class BloodTransferItemSerializer(CleanModelSerializer):
    class Meta:
        model = BloodTransferItem
        fields = [
            "id",
            "blood_transfer",
            "request_response",
            "sending_hospital",
            "receiving_hospital",
            "response_item",
            "source_blood_unit",
            "blood_group",
            "component_type",
            "expiry_date",
            "source_unit_number",
            "source_collected_at",
            "item_status",
        ]
        read_only_fields = ["id"]


class BloodTransferSerializer(CleanModelSerializer):
    items = BloodTransferItemSerializer(many=True, read_only=True)

    class Meta:
        model = BloodTransfer
        fields = [
            "id",
            "request_response",
            "sending_hospital",
            "receiving_hospital",
            "status",
            "dispatched_at",
            "received_at",
            "received_by",
            "items",
        ]
        read_only_fields = ["id", "dispatched_at", "received_at"]
