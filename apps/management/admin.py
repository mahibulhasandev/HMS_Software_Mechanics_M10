from django.contrib import admin

from apps.management.models import (
    AssetCategory,
    Asset,
    AssetAllocation,
)


@admin.register(AssetCategory)
class AssetCategoryAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "hospital",
        "is_active",
        "created_at",
    )
    list_filter = ("is_active",)
    search_fields = ("name",)


@admin.register(Asset)
class AssetAdmin(admin.ModelAdmin):
    list_display = (
        "asset_code",
        "name",
        "category",
        "hospital",
        "status",
        "condition",
    )
    list_filter = ("status", "condition")
    search_fields = ("asset_code", "name", "serial_number")


@admin.register(AssetAllocation)
class AssetAllocationAdmin(admin.ModelAdmin):
    list_display = (
        "asset",
        "employee",
        "department",
        "hospital",
        "allocated_at",
        "returned_at",
    )
    list_filter = ("allocated_at",)