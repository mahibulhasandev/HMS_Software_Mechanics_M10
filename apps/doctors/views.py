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
- No perform_create() / perform_update() overrides are needed: DoctorSerializer
  already handles hospital assignment from the request context.
"""

from rest_framework import viewsets, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.doctors.models import Doctor
from apps.doctors.serializers import DoctorSerializer
from apps.doctors.permissions import IsDoctorTenantPermission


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

        return (
            Doctor.objects.filter(hospital_id=hospital_id)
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
        instance.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
