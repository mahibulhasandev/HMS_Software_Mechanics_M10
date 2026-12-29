"""
Doctor Management ViewSet.

Security model
--------------
- Uses ``SessionAuthentication`` explicitly (no DRF-global default is set in
  this project's REST_FRAMEWORK dict, so each view must declare its own).
- Permission: ``IsDoctorTenantPermission`` — verifies active, approved Employee
  membership in the EXACT hospital specified by X-Hospital-ID before any access.
- Queryset is ALWAYS filtered by the verified hospital: a staff member from
  Hospital A cannot see Hospital B doctors even if they forge the header,
  because has_permission() will reject their Employee check first.
- Serializer context always includes the request so DoctorSerializer can
  perform its own tenant-aware field validation.
- Doctor profile creation translates a concurrent duplicate employee linkage
  into a validation response while retaining the model OneToOne constraint.
"""

from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from rest_framework import viewsets, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.doctors.models import Doctor, DoctorDepartment
from apps.doctors.serializers import (
    DoctorDepartmentSerializer,
    DoctorDepartmentWriteSerializer,
    DoctorSerializer,
)
from apps.doctors.permissions import IsDoctorTenantPermission, _resolve_hospital_id
from apps.hospitals.permissions import IsHospitalAdminUser
from apps.core.models import EmployeeRole


class DoctorDepartmentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = DoctorDepartmentSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsDoctorTenantPermission]

    def get_queryset(self):
        hospital_id = getattr(self.request, "resolved_hospital_id", None)
        if not hospital_id:
            return DoctorDepartment.objects.none()
        return DoctorDepartment.objects.filter(
            hospital_id=hospital_id,
            is_active=True,
        ).order_by("name")


class HospitalAdminDoctorDepartmentViewSet(viewsets.ModelViewSet):
    """
    /api/admin/doctor-departments/
    Hospital-scoped DoctorDepartment management strictly for Hospital Admins
    (and Superusers with explicit X-Hospital-ID). Preserves /api/doctor-departments/
    as a read-only directory for general hospital staff.
    """

    serializer_class = DoctorDepartmentWriteSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsHospitalAdminUser]
    http_method_names = ["get", "post", "patch", "put", "head", "options"]

    def _require_hospital_id(self):
        hospital_id = _resolve_hospital_id(self.request, self)
        if not hospital_id:
            raise PermissionDenied("Valid hospital context (X-Hospital-ID header) is required.")
        return hospital_id

    def get_queryset(self):
        hospital_id = _resolve_hospital_id(self.request, self)
        if not hospital_id:
            return DoctorDepartment.objects.none()
        return DoctorDepartment.objects.filter(hospital_id=hospital_id).order_by("name")

    def perform_create(self, serializer):
        hospital_id = self._require_hospital_id()
        try:
            with transaction.atomic():
                serializer.save(hospital_id=hospital_id)
        except IntegrityError:
            raise ValidationError(
                {"name": "A doctor department with this name already exists in this hospital."}
            )

    def perform_update(self, serializer):
        self._require_hospital_id()
        try:
            with transaction.atomic():
                serializer.save()
        except IntegrityError:
            raise ValidationError(
                {"name": "A doctor department with this name already exists in this hospital."}
            )


class DoctorViewSet(viewsets.ModelViewSet):
    """
    /api/doctors/

    Actions
    -------
    GET    /api/doctors/           list    – active staff of the hospital
    POST   /api/doctors/           create  – hospital admin only
    GET    /api/doctors/{id}/      retrieve – active staff
    PUT    /api/doctors/{id}/      update   – hospital admin only
    PATCH  /api/doctors/{id}/      partial  – hospital admin only
    DELETE /api/doctors/{id}/      destroy  – hospital admin only

    Tenant isolation
    ----------------
    ``get_queryset()`` filters by ``resolved_hospital_id`` that is attached to
    the request by ``IsDoctorTenantPermission.has_permission()``.  This means
    the queryset is already tenant-scoped before DRF ever iterates over it for
    list responses, eliminating the list-endpoint header-spoof risk.
    """

    serializer_class = DoctorSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsDoctorTenantPermission]

    # ------------------------------------------------------------------ #
    # Queryset                                                             #
    # ------------------------------------------------------------------ #

    def get_queryset(self):
        """
        Return only the doctors that belong to the verified tenant hospital.

        ``resolved_hospital_id`` is set on the request object by
        ``IsDoctorTenantPermission.has_permission()`` before this method runs.
        If it is somehow absent (e.g. unauthenticated code paths during schema
        generation), return an empty queryset to be safe.
        """
        hospital_id = getattr(self.request, "resolved_hospital_id", None)
        if not hospital_id:
            return Doctor.objects.none()

        queryset = Doctor.objects.filter(hospital_id=hospital_id)
        include_inactive = self.request.query_params.get("include_inactive", "").lower() in {
            "1", "true", "yes",
        }
        employee = getattr(self.request, "active_employee", None)
        is_admin = self.request.user.is_superuser or (
            employee is not None and employee.role == EmployeeRole.HOSPITAL_ADMIN
        )
        is_admin_detail_action = is_admin and self.action in {
            "retrieve", "update", "partial_update", "destroy",
        }
        if include_inactive:
            if not is_admin:
                raise PermissionDenied("Only hospital administrators may include inactive doctors.")
        elif not is_admin_detail_action:
            queryset = queryset.filter(status=Doctor.Status.ACTIVE)

        return (
            queryset
            .select_related("hospital", "department", "specialization", "employee")
            .order_by("first_name", "last_name")
        )

    # ------------------------------------------------------------------ #
    # Serializer context                                                   #
    # ------------------------------------------------------------------ #

    def get_serializer_context(self):
        """Always include the request so DoctorSerializer can resolve the tenant."""
        context = super().get_serializer_context()
        context["request"] = self.request
        return context

    def perform_create(self, serializer):
        employee = serializer.validated_data.get("employee")
        try:
            with transaction.atomic():
                serializer.save()
        except IntegrityError:
            # The OneToOne database constraint is the final concurrent-request
            # guard. Convert a duplicate Employee profile race into a validation
            # response instead of an unhandled server error.
            if employee and Doctor.objects.filter(employee_id=employee.id).exists():
                raise ValidationError({"employee": "Employee already has a Doctor profile."})
            raise

    # ------------------------------------------------------------------ #
    # Object-level permission enforcement                                  #
    # ------------------------------------------------------------------ #

    def get_object(self):
        """
        Standard DRF object retrieval with explicit object-level permission
        check.  This prevents cross-hospital access on retrieve/update/delete
        even if a crafted PK happens to exist in another hospital.
        """
        obj = super().get_object()
        self.check_object_permissions(self.request, obj)
        return obj

    # ------------------------------------------------------------------ #
    # Destroy — return 204 No Content                                     #
    # ------------------------------------------------------------------ #

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        try:
            instance.delete()
        except ProtectedError:
            raise ValidationError(
                {
                    "detail": "Cannot delete this doctor because related schedules, appointments, or clinical records exist."
                }
            )
        return Response(status=status.HTTP_204_NO_CONTENT)
