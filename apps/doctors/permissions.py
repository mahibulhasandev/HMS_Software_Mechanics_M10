from rest_framework.permissions import BasePermission, SAFE_METHODS
from apps.patients.permissions import get_active_employee_for_hospital


def get_hospital_id_from_request(request):
    hospital_id = request.headers.get("X-Hospital-ID") or request.query_params.get("hospital")
    if not hospital_id and isinstance(request.data, dict):
        hospital_id = request.data.get("hospital")
    return hospital_id


class IsHospitalStaffReadOrAdminDoctorWrite(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return True

        if request.user.is_superuser:
            return True

        employee = get_active_employee_for_hospital(request.user, obj.hospital_id)
        if not employee:
            return False

        if employee.role in {"hospital_admin", "admin"}:
            return True

        if request.method in {"PUT", "PATCH"} and employee.role == "doctor":
            return bool(obj.employee_id and obj.employee_id == employee.id)

        return False