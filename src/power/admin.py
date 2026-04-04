from django.contrib import admin
from django.utils import timezone

from .models import PowerOutageEvent, PowerStatus


@admin.register(PowerStatus)
class PowerStatusAdmin(admin.ModelAdmin):
    list_display = ("is_on", "last_updated")
    list_filter = ("is_on",)


@admin.register(PowerOutageEvent)
class PowerOutageEventAdmin(admin.ModelAdmin):
    list_display = ("started_at", "ended_at", "display_duration", "is_ongoing")
    list_filter = ("started_at",)
    ordering = ("-started_at",)

    @admin.display(description="Duration")
    def display_duration(self, obj):
        td = obj.duration
        total_seconds = int(td.total_seconds())
        hours, remainder = divmod(total_seconds, 3600)
        minutes, _ = divmod(remainder, 60)
        if hours > 0:
            return f"{hours}h {minutes}m"
        return f"{minutes}m"

    @admin.display(boolean=True, description="Ongoing")
    def is_ongoing(self, obj):
        return obj.is_ongoing
