from django.db import models


class TelegramSubscriber(models.Model):
    chat_id = models.BigIntegerField(unique=True, help_text="Telegram chat ID")
    username = models.CharField(max_length=100, blank=True, help_text="Telegram username")
    name = models.CharField(max_length=100, blank=True, help_text="User's name")
    is_active = models.BooleanField(default=True, help_text="Whether to send notifications to this subscriber")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = "Telegram Subscriber"
        verbose_name_plural = "Telegram Subscribers"
        ordering = ['-created_at']
    
    def __str__(self):
        return f"{self.name} - {self.chat_id}"


class PowerNotification(models.Model):
    power_is_on = models.BooleanField()
    is_sent = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    attempts = models.IntegerField(default=0)
    last_error = models.TextField(blank=True)
    # SMS channel is tracked separately so a failure in one channel
    # never blocks or duplicates the other.
    sms_sent = models.BooleanField(default=False)
    sms_sent_at = models.DateTimeField(null=True, blank=True)
    sms_attempts = models.IntegerField(default=0)
    sms_last_error = models.TextField(blank=True)
    # Comma-separated numbers that already received this notification, so
    # retries only go to the numbers that failed (each SMS costs airtime).
    sms_delivered_to = models.TextField(blank=True)
    sms_last_attempt_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Power Notification"
        verbose_name_plural = "Power Notifications"
        ordering = ['-created_at']

    def __str__(self):
        status = "ON" if self.power_is_on else "OFF"
        sent = "Sent" if self.is_sent else "Pending"
        return f"Power {status} - {sent} - {self.created_at}"