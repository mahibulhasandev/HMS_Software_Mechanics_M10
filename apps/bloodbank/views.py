from django.db.models import ProtectedError, Q
from rest_framework import status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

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
from .permissions import (
    IsHospitalStaffForBloodBank,
    get_active_employee_for_hospital,
    get_active_user_hospital_ids,
    resolve_request_hospital_id,
)
from .serializers import (
    BloodDonationSerializer,
    BloodDonorSerializer,
    BloodGroupSerializer,
    BloodIssueSerializer,
    BloodRequestItemSerializer,
    BloodRequestResponseItemSerializer,
    BloodRequestResponseSerializer,
    BloodRequestSerializer,
    BloodScreeningTestSerializer,
    BloodTransferItemSerializer,
    BloodTransferSerializer,
    BloodUnitSerializer,
    CrossmatchTestSerializer,
    HospitalConnectionSerializer,
)
from .services import (
    dispatch_blood_transfer,
    issue_blood_unit,
    receive_blood_transfer,
    record_blood_donation,
    respond_to_hospital_connection,
    sync_unit_status_from_screening,
)


class BaseBloodBankViewSet(viewsets.ModelViewSet):
    """Base ViewSet enforcing SessionAuth, RBAC, and hospital-scoped querysets."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsHospitalStaffForBloodBank]

    def _requested_hospital(self):
        return resolve_request_hospital_id(self.request)

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        hospital_id = self._requested_hospital()

        if user.is_superuser:
            return qs.filter(hospital_id=hospital_id) if hospital_id else qs

        user_hospitals = get_active_user_hospital_ids(user)
        if not user_hospitals:
            return qs.none()

        if hospital_id:
            if str(hospital_id) not in {str(h) for h in user_hospitals}:
                return qs.none()
            return qs.filter(hospital_id=hospital_id)

        return qs.filter(hospital_id__in=user_hospitals)

    def perform_create(self, serializer):
        user = self.request.user
        hospital = serializer.validated_data.get("hospital")
        if not user.is_superuser and hospital is not None:
            emp = get_active_employee_for_hospital(user, hospital.id)
            if not emp:
                raise PermissionDenied("You do not have active staff access for this hospital.")
        serializer.save()

    def destroy(self, request, *args, **kwargs):
        try:
            return super().destroy(request, *args, **kwargs)
        except ProtectedError:
            raise ValidationError(
                {"detail": "Cannot delete this record because other records depend on it."}
            )


class BloodGroupViewSet(viewsets.ModelViewSet):
    """Global blood group lookup API (read for all staff, write for admins/superusers)."""

    queryset = BloodGroup.objects.all()
    serializer_class = BloodGroupSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsHospitalStaffForBloodBank]
    filterset_fields = ["abo", "rh_factor"]
    search_fields = ["code"]


class BloodDonorViewSet(BaseBloodBankViewSet):
    queryset = BloodDonor.objects.select_related("hospital", "blood_group").all()
    serializer_class = BloodDonorSerializer
    filterset_fields = ["hospital", "blood_group", "gender", "eligibility_status"]
    search_fields = ["donor_number", "full_name", "phone"]


class BloodDonationViewSet(BaseBloodBankViewSet):
    queryset = BloodDonation.objects.select_related("hospital", "donor", "collected_by").all()
    serializer_class = BloodDonationSerializer
    filterset_fields = ["hospital", "donor", "status"]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        donor = serializer.validated_data["donor"]
        if not request.user.is_superuser:
            emp = get_active_employee_for_hospital(request.user, donor.hospital_id)
            if not emp:
                raise PermissionDenied("You do not have active staff access for this hospital.")
        else:
            emp = None
        collected_by = serializer.validated_data.get("collected_by") or emp
        donation = record_blood_donation(
            donor=donor,
            volume_ml=serializer.validated_data["volume_ml"],
            collected_by=collected_by,
            donated_at=serializer.validated_data.get("donated_at"),
        )
        out = self.get_serializer(donation)
        return Response(out.data, status=status.HTTP_201_CREATED)


class BloodUnitViewSet(BaseBloodBankViewSet):
    queryset = BloodUnit.objects.select_related("hospital", "blood_group", "donation").all()
    serializer_class = BloodUnitSerializer
    filterset_fields = ["hospital", "blood_group", "component_type", "source_type", "status"]
    search_fields = ["unit_number", "storage_location"]


class BloodScreeningTestViewSet(BaseBloodBankViewSet):
    queryset = BloodScreeningTest.objects.select_related("hospital", "blood_unit", "tested_by").all()
    serializer_class = BloodScreeningTestSerializer
    filterset_fields = ["hospital", "blood_unit", "test_type", "result"]

    def perform_create(self, serializer):
        super().perform_create(serializer)
        sync_unit_status_from_screening(serializer.instance.blood_unit)

    def perform_update(self, serializer):
        super().perform_update(serializer)
        sync_unit_status_from_screening(serializer.instance.blood_unit)


class BloodRequestViewSet(BaseBloodBankViewSet):
    queryset = (
        BloodRequest.objects.select_related(
            "hospital", "patient", "requested_by_doctor", "created_by"
        )
        .prefetch_related("items")
        .all()
    )
    serializer_class = BloodRequestSerializer
    filterset_fields = ["hospital", "urgency", "scope", "status"]
    search_fields = ["clinical_reason"]


class BloodRequestItemViewSet(BaseBloodBankViewSet):
    queryset = BloodRequestItem.objects.select_related(
        "hospital", "blood_request", "blood_group"
    ).all()
    serializer_class = BloodRequestItemSerializer
    filterset_fields = ["hospital", "blood_request", "blood_group", "component_type"]


class CrossmatchTestViewSet(BaseBloodBankViewSet):
    queryset = CrossmatchTest.objects.select_related(
        "hospital", "blood_unit", "patient", "blood_request_item", "tested_by"
    ).all()
    serializer_class = CrossmatchTestSerializer
    filterset_fields = ["hospital", "blood_unit", "patient", "result"]


class BloodIssueViewSet(BaseBloodBankViewSet):
    queryset = BloodIssue.objects.select_related(
        "hospital", "blood_unit", "patient", "crossmatch_test", "blood_request", "issued_by"
    ).all()
    serializer_class = BloodIssueSerializer
    filterset_fields = ["hospital", "patient", "status"]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        crossmatch_test = serializer.validated_data["crossmatch_test"]
        if not request.user.is_superuser:
            emp = get_active_employee_for_hospital(request.user, crossmatch_test.hospital_id)
            if not emp:
                raise PermissionDenied("You do not have active staff access for this hospital.")
        else:
            emp = None
        issued_by = serializer.validated_data.get("issued_by") or emp
        issue = issue_blood_unit(
            crossmatch_test=crossmatch_test,
            issued_by=issued_by,
            blood_request=serializer.validated_data.get("blood_request"),
        )
        out = self.get_serializer(issue)
        return Response(out.data, status=status.HTTP_201_CREATED)


class BaseNetworkViewSet(viewsets.ModelViewSet):
    """Base ViewSet for inter-hospital network models shared between two hospitals."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsHospitalStaffForBloodBank]
    hospital_pair_fields = ()

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if user.is_superuser:
            return qs
        user_hospitals = get_active_user_hospital_ids(user)
        if not user_hospitals:
            return qs.none()
        query = Q()
        for field in self.hospital_pair_fields:
            query |= Q(**{f"{field}__in": user_hospitals})
        return qs.filter(query)


class HospitalConnectionViewSet(BaseNetworkViewSet):
    queryset = HospitalConnection.objects.select_related(
        "requester_hospital", "receiver_hospital", "responded_by"
    ).all()
    serializer_class = HospitalConnectionSerializer
    hospital_pair_fields = ("requester_hospital_id", "receiver_hospital_id")
    filterset_fields = ["status", "requester_hospital", "receiver_hospital"]

    @action(detail=True, methods=["post"])
    def respond(self, request, pk=None):
        connection = self.get_object()
        new_status = request.data.get("status")
        if not new_status:
            raise ValidationError({"status": "Target status is required."})
        responded_by = None
        if not request.user.is_superuser:
            responded_by = get_active_employee_for_hospital(
                request.user, connection.receiver_hospital_id
            )
            if not responded_by:
                raise PermissionDenied(
                    "Only active staff of the receiving hospital can respond to this connection."
                )
        updated = respond_to_hospital_connection(
            connection=connection, new_status=new_status, responded_by=responded_by
        )
        return Response(self.get_serializer(updated).data)


class BloodRequestResponseViewSet(BaseNetworkViewSet):
    queryset = (
        BloodRequestResponse.objects.select_related(
            "requesting_hospital", "responding_hospital", "blood_request", "connection"
        )
        .prefetch_related("items")
        .all()
    )
    serializer_class = BloodRequestResponseSerializer
    hospital_pair_fields = ("requesting_hospital_id", "responding_hospital_id")
    filterset_fields = ["status", "requesting_hospital", "responding_hospital"]


class BloodRequestResponseItemViewSet(BaseNetworkViewSet):
    queryset = BloodRequestResponseItem.objects.select_related(
        "requesting_hospital", "response", "blood_request", "blood_request_item", "blood_group"
    ).all()
    serializer_class = BloodRequestResponseItemSerializer
    hospital_pair_fields = ("requesting_hospital_id", "response__responding_hospital_id")


class BloodTransferViewSet(BaseNetworkViewSet):
    queryset = (
        BloodTransfer.objects.select_related(
            "request_response", "sending_hospital", "receiving_hospital", "received_by"
        )
        .prefetch_related("items")
        .all()
    )
    serializer_class = BloodTransferSerializer
    hospital_pair_fields = ("sending_hospital_id", "receiving_hospital_id")
    filterset_fields = ["status", "sending_hospital", "receiving_hospital"]

    @action(detail=True, methods=["post"], url_path="dispatch")
    def dispatch_transfer(self, request, pk=None):
        transfer = self.get_object()
        if not request.user.is_superuser:
            emp = get_active_employee_for_hospital(request.user, transfer.sending_hospital_id)
            if not emp:
                raise PermissionDenied(
                    "Only active staff of the sending hospital can dispatch this transfer."
                )
        updated = dispatch_blood_transfer(transfer=transfer)
        return Response(self.get_serializer(updated).data)

    @action(detail=True, methods=["post"])
    def receive(self, request, pk=None):
        transfer = self.get_object()
        received_by = None
        if not request.user.is_superuser:
            received_by = get_active_employee_for_hospital(
                request.user, transfer.receiving_hospital_id
            )
            if not received_by:
                raise PermissionDenied(
                    "Only active staff of the receiving hospital can receive this transfer."
                )
        updated, created_units = receive_blood_transfer(
            transfer=transfer, received_by=received_by
        )
        data = self.get_serializer(updated).data
        data["received_unit_ids"] = [str(u.id) for u in created_units]
        return Response(data)


class BloodTransferItemViewSet(BaseNetworkViewSet):
    queryset = BloodTransferItem.objects.select_related(
        "blood_transfer", "sending_hospital", "receiving_hospital", "source_blood_unit"
    ).all()
    serializer_class = BloodTransferItemSerializer
    hospital_pair_fields = ("sending_hospital_id", "receiving_hospital_id")
    filterset_fields = ["item_status", "sending_hospital", "receiving_hospital"]
