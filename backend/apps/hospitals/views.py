from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError, NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.filters import SearchFilter, OrderingFilter
from django_filters.rest_framework import DjangoFilterBackend

from apps.hospitals.models import Hospital
from apps.hospitals.permissions import IsPlatformSuperAdmin, IsHospitalAdminUser
from apps.hospitals.serializers import (
    AssignInitialHospitalAdminSerializer,
    PlatformHospitalSerializer,
    HospitalProfileSerializer,
)
from apps.clinic.permissions import get_hospital_id_from_request
from apps.patients.permissions import get_active_employee_for_hospital
from apps.core.models import ApprovalStatus, Employee, EmployeeRole, EmploymentStatus
from apps.core.serializers import EmployeeSerializer

User = get_user_model()


class PlatformHospitalViewSet(viewsets.ModelViewSet):
    """
    Platform Super Admin Hospital Management API.
    Base URL: /api/platform/hospitals/

    Endpoints:
    - GET /: List all hospitals with filtering & search.
    - POST /: Create a new hospital tenant.
    - GET /{id}/: Retrieve hospital details.
    - PATCH / PUT /{id}/: Update hospital details.
    - POST /{id}/activate/: Activate a suspended hospital.
    - POST /{id}/suspend/: Suspend an active hospital.
    """
    queryset = Hospital.objects.all().order_by("name")
    serializer_class = PlatformHospitalSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsPlatformSuperAdmin]
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ["status", "timezone"]
    search_fields = ["name", "registration_number", "email", "phone"]
    ordering_fields = ["name", "registration_number", "created_at", "status"]

    @action(detail=True, methods=["post"], url_path="activate")
    def activate(self, request, pk=None):
        """
        POST /api/platform/hospitals/{id}/activate/
        Transition hospital to ACTIVE status.
        """
        hospital = self.get_object()
        if hospital.status == Hospital.Status.ACTIVE:
            return Response(
                {"detail": "Hospital is already active."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            hospital.status = Hospital.Status.ACTIVE
            hospital.save(update_fields=["status", "updated_at"])

        return Response(
            {
                "message": f"Hospital '{hospital.name}' has been activated successfully.",
                "hospital": self.get_serializer(hospital).data,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="suspend")
    def suspend(self, request, pk=None):
        """
        POST /api/platform/hospitals/{id}/suspend/
        Transition hospital to SUSPENDED status.
        """
        hospital = self.get_object()
        if hospital.status == Hospital.Status.SUSPENDED:
            return Response(
                {"detail": "Hospital is already suspended."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            hospital.status = Hospital.Status.SUSPENDED
            hospital.save(update_fields=["status", "updated_at"])

        return Response(
            {
                "message": f"Hospital '{hospital.name}' has been suspended.",
                "hospital": self.get_serializer(hospital).data,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="assign-admin")
    def assign_admin(self, request, pk=None):
        """
        POST /api/platform/hospitals/{id}/assign-admin/
        Platform Super Admin-only endpoint to atomically provision the initial
        Hospital Admin (User + Employee) for an existing hospital.
        """
        hospital_ref = self.get_object()

        with transaction.atomic():
            hospital = Hospital.objects.select_for_update().get(pk=hospital_ref.pk)
            if Employee.objects.select_for_update().filter(
                hospital=hospital, role=EmployeeRole.HOSPITAL_ADMIN
            ).exists():
                raise ValidationError({
                    "non_field_errors": [
                        "This hospital already has a Hospital Admin record. Initial admin provisioning is only allowed once."
                    ]
                })

            serializer = AssignInitialHospitalAdminSerializer(
                data=request.data, context={"hospital": hospital}
            )
            serializer.is_valid(raise_exception=True)
            v = serializer.validated_data

            user = User.objects.create_user(
                email=v["email"],
                phone=v["phone"],
                password=v["password"],
                first_name=v["first_name"],
                last_name=v["last_name"],
            )
            employee = Employee(
                user=user,
                hospital=hospital,
                department=None,
                employee_id=v["employee_id"],
                designation=v["designation"],
                role=EmployeeRole.HOSPITAL_ADMIN,
                joining_date=v["joining_date"],
                employment_status=EmploymentStatus.ACTIVE,
                approval_status=ApprovalStatus.APPROVED,
                approved_at=timezone.now(),
            )
            employee.full_clean()
            employee.save()

        return Response(
            {
                "message": f"Initial Hospital Admin assigned for '{hospital.name}'.",
                "employee": EmployeeSerializer(employee).data,
            },
            status=status.HTTP_201_CREATED,
        )


class HospitalProfileView(APIView):
    """
    Hospital Admin Profile API.
    Base URL: /api/admin/hospital-profile/

    Endpoints:
    - GET /: Retrieve current hospital profile.
    - PATCH /: Update permitted hospital contact and address fields.
    - PUT /: Full update of permitted fields (protected fields remain read‑only).
    Protected fields (id, registration_number, status, created_at, updated_at) cannot be changed.
    """
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsHospitalAdminUser]

    def _get_hospital(self, request):
        user = request.user
        hospital_id = get_hospital_id_from_request(request)

        if not hospital_id:
            # If no header, check if user is admin in exactly one hospital
            if not user.is_superuser:
                admin_emps = user.employee_profiles.filter(
                    role=EmployeeRole.HOSPITAL_ADMIN,
                    approval_status="approved",
                    employment_status="active",
                )
                if admin_emps.count() == 1:
                    hospital_id = str(admin_emps.first().hospital_id)
                else:
                    raise ValidationError({
                        "hospital_id": "Hospital context (X-Hospital-ID header or hospital parameter) is required."
                    })
            else:
                raise ValidationError({
                    "hospital_id": "Hospital context (X-Hospital-ID header or hospital parameter) is required."
                })

        # Membership verification for non-superuser
        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, hospital_id)
            if not employee or employee.role != EmployeeRole.HOSPITAL_ADMIN:
                raise PermissionDenied("You are not an authorized administrator for this hospital.")
            request.active_employee = employee

        try:
            return Hospital.objects.get(id=hospital_id)
        except Hospital.DoesNotExist:
            raise NotFound("Hospital not found.")

    def get(self, request):
        hospital = self._get_hospital(request)
        serializer = HospitalProfileSerializer(hospital)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request):
        hospital = self._get_hospital(request)
        serializer = HospitalProfileSerializer(
            hospital,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(
            {
                "message": "Hospital profile updated successfully.",
                "hospital": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def put(self, request):
        """Full update of mutable hospital fields.
        Uses the same serializer but with ``partial=False`` so all required
        fields must be supplied.  Read‑only fields remain protected.
        """
        hospital = self._get_hospital(request)
        serializer = HospitalProfileSerializer(
            hospital,
            data=request.data,
            partial=False,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(
            {
                "message": "Hospital profile fully updated successfully.",
                "hospital": serializer.data,
            },
            status=status.HTTP_200_OK,
        )
