
from django.contrib import admin
from .models import Employee


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = (
        "employee_id",
        "user",
        "hospital",
        "role",
        "approval_status",
        "employment_status",
    )

    list_filter = (
        "role",
        "approval_status",
        "employment_status",
        "hospital",
    )

    search_fields = (
        "employee_id",
        "user__email",
        "user__phone",
    )
