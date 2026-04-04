from django.contrib import admin

from .models import TelegramSubscriber, PowerNotification


@admin.register(TelegramSubscriber)
class TelegramSubscriberAdmin(admin.ModelAdmin):
    list_display = ("chat_id", "username", "name", "is_active")
    list_filter = ("is_active",)
    search_fields = ("username", "name")


@admin.register(PowerNotification)
class PowerNotificationAdmin(admin.ModelAdmin):
    list_display = ("power_is_on", "is_sent", "created_at", "sent_at", "attempts")
    list_filter = ("is_sent", "power_is_on")
    readonly_fields = ("power_is_on", "is_sent", "created_at", "sent_at", "attempts", "last_error")
