from django.contrib import admin

from .models import Device


@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "device_type",
        "ip_address",
        "mac_address",
        "is_active",
        "updated_at",
    )
    list_filter = ("device_type", "is_active")
    search_fields = ("name", "slug", "ip_address", "mac_address", "description")
    readonly_fields = ("id", "created_at", "updated_at")
    prepopulated_fields = {"slug": ("name",)}
