from django.db import models
from django_lifecycle import LifecycleModel, hook
import logging

logger = logging.getLogger(__name__)


class PowerStatus(LifecycleModel):
    is_on = models.BooleanField(default=False)
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Power Status"
        verbose_name_plural = "Power Statuses"
    
    def __str__(self):
        status = "ON" if self.is_on else "OFF"
        return f"Power is {status} - {self.last_updated}"
    
    @hook('after_update', when='is_on', has_changed=True)
    def notify_power_status_change(self):
        """Create a pending notification record when power status changes."""
        try:
            from notifications.models import PowerNotification
            PowerNotification.objects.create(power_is_on=self.is_on)
        except Exception as e:
            logger.error(f"Failed to create power notification record: {e}")