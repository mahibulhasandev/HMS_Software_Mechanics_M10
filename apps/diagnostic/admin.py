from django.contrib import admin
from django.core.exceptions import PermissionDenied

from apps.patients.permissions import get_employee_model_and_enums

from .models import (
    DiagnosticReport,
    DiagnosticTest,
    ReportAccessToken,
    ReportDelivery,
    TestCategory,
    TestOrder,
    TestOrderItem,
    TestResult,
)


class BaseHospitalScopedAdmin(admin.ModelAdmin):
    """
    Base ModelAdmin providing multi-tenant queryset and form scoping in Django Admin.
    - Superusers retain unrestricted access.
    - Staff users with approved, active Employee membership are scoped to their
      authorized hospital(s).
    - Users without an active approved Employee record see no records.
    """

    def _get_active_employees(self, request):
        Employee, EmployeeRole, ApprovalStatus, EmploymentStatus = get_employee_model_and_enums()
        if not Employee:
            return None, EmployeeRole
        employees = list(
            Employee.objects.filter(
                user=request.user,
                approval_status=ApprovalStatus.APPROVED,
                employment_status=EmploymentStatus.ACTIVE,
            )
        )
        return employees, EmployeeRole

    def _get_user_hospital_ids(self, request):
        employees, _ = self._get_active_employees(request)
        if employees is None:
            return None
        return [emp.hospital_id for emp in employees]

    def _has_admin_write_role(self, request, for_delete=False):
        if not request.user or not request.user.is_authenticated or not request.user.is_active:
            return False
        if request.user.is_superuser:
            return True

        employees, EmployeeRole = self._get_active_employees(request)
        if not employees or not EmployeeRole:
            return False

        if for_delete:
            allowed_roles = {EmployeeRole.HOSPITAL_ADMIN}
        else:
            allowed_roles = {
                EmployeeRole.HOSPITAL_ADMIN,
                EmployeeRole.LAB_TECHNICIAN,
                EmployeeRole.DOCTOR,
                EmployeeRole.RECEPTIONIST,
            }
        return any(emp.role in allowed_roles for emp in employees)

    def has_add_permission(self, request):
        if not super().has_add_permission(request):
            return False
        return self._has_admin_write_role(request, for_delete=False)

    def has_change_permission(self, request, obj=None):
        if not super().has_change_permission(request, obj=obj):
            return False
        if request.user.is_superuser:
            return True
        if obj is not None:
            user_hospitals = self._get_user_hospital_ids(request)
            if not user_hospitals or getattr(obj, "hospital_id", None) not in user_hospitals:
                return False
        return self._has_admin_write_role(request, for_delete=False)

    def has_delete_permission(self, request, obj=None):
        if not super().has_delete_permission(request, obj=obj):
            return False
        if request.user.is_superuser:
            return True
        if obj is not None:
            user_hospitals = self._get_user_hospital_ids(request)
            if not user_hospitals or getattr(obj, "hospital_id", None) not in user_hospitals:
                return False
        return self._has_admin_write_role(request, for_delete=True)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if not request.user or not request.user.is_authenticated:
            return qs.none()
        if request.user.is_superuser:
            return qs

        user_hospitals = self._get_user_hospital_ids(request)
        if user_hospitals is None:
            return qs.none()

        return qs.filter(hospital_id__in=user_hospitals)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if request.user and not request.user.is_superuser:
            user_hospitals = self._get_user_hospital_ids(request)
            if user_hospitals is not None:
                related_model = db_field.related_model
                if db_field.name == "hospital" and related_model is not None:
                    kwargs["queryset"] = related_model.objects.filter(id__in=user_hospitals)
                elif related_model is not None and hasattr(related_model, "hospital_id"):
                    kwargs["queryset"] = related_model.objects.filter(hospital_id__in=user_hospitals)
                elif related_model is not None and hasattr(related_model, "hospital"):
                    kwargs["queryset"] = related_model.objects.filter(hospital_id__in=user_hospitals)

        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if request.user and not request.user.is_superuser:
            user_hospitals = self._get_user_hospital_ids(request)
            if not user_hospitals:
                raise PermissionDenied("You do not have active hospital access.")

            current_hospital_id = getattr(obj, "hospital_id", None)
            if not current_hospital_id:
                if len(user_hospitals) == 1:
                    obj.hospital_id = user_hospitals[0]
                    current_hospital_id = obj.hospital_id
                else:
                    raise PermissionDenied(
                        "Please specify a hospital because you belong to multiple active hospitals."
                    )

            if current_hospital_id not in user_hospitals:
                raise PermissionDenied("You cannot save records for another hospital.")

        super().save_model(request, obj, form, change)

@admin.register(TestCategory)
class TestCategoryAdmin(BaseHospitalScopedAdmin):
    list_display = ("id", "hospital_id", "name", "is_active")
    list_filter = ("hospital_id", "is_active")
    search_fields = ("name",)


@admin.register(DiagnosticTest)
class DiagnosticTestAdmin(BaseHospitalScopedAdmin):
    list_display = (
        "id",
        "hospital_id",
        "test_code",
        "name",
        "category",
        "price",
        "is_active",
    )
    list_filter = ("hospital_id", "is_active", "category")
    search_fields = ("test_code", "name")


@admin.register(TestOrder)
class TestOrderAdmin(BaseHospitalScopedAdmin):
    list_display = (
        "id",
        "hospital_id",
        "patient",
        "source_type",
        "status",
        "created_at",
    )
    list_filter = ("hospital_id", "source_type", "status")
    search_fields = ("id", "patient__patient_number", "patient__phone")


@admin.register(TestOrderItem)
class TestOrderItemAdmin(BaseHospitalScopedAdmin):
    list_display = (
        "id",
        "hospital_id",
        "test_order",
        "diagnostic_test",
        "manual_test_name",
        "status",
        "sample_collected_at",
    )
    list_filter = ("hospital_id", "status")
    search_fields = ("id", "diagnostic_test__name", "diagnostic_test__test_code", "manual_test_name")


@admin.register(TestResult)
class TestResultAdmin(BaseHospitalScopedAdmin):
    list_display = (
        "id",
        "hospital_id",
        "test_order_item",
        "parameter_name",
        "result_value",
        "flag",
    )
    list_filter = ("hospital_id",)
    search_fields = ("parameter_name", "result_value")


@admin.register(DiagnosticReport)
class DiagnosticReportAdmin(BaseHospitalScopedAdmin):
    list_display = (
        "id",
        "hospital_id",
        "test_order",
        "report_number",
        "status",
        "verified_at",
        "released_at",
    )
    list_filter = ("hospital_id", "status")
    search_fields = ("report_number",)


@admin.register(ReportAccessToken)
class ReportAccessTokenAdmin(BaseHospitalScopedAdmin):
    list_display = ("id", "hospital_id", "report", "expires_at", "revoked_at", "created_at")
    list_filter = ("hospital_id",)
    readonly_fields = (
        "id",
        "hospital_id",
        "report",
        "token_hash",
        "expires_at",
        "revoked_at",
        "created_by_hospital_user_id",
        "created_at",
    )
    search_fields = ("id", "report__report_number")


@admin.register(ReportDelivery)
class ReportDeliveryAdmin(BaseHospitalScopedAdmin):
    list_display = (
        "id",
        "hospital_id",
        "report",
        "method",
        "delivered_to",
        "delivered_at",
    )
    list_filter = ("hospital_id", "method")
    search_fields = ("report__report_number", "delivered_to")
