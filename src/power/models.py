from django.db import models
from django.utils import timezone
from django_lifecycle import LifecycleModel, hook
import logging

logger = logging.getLogger(__name__)


def _is_outage_tracking_enabled():
    """Check if the power_outage_calendar_v2 waffle flag is globally active."""
    try:
        from waffle.models import Flag
        return Flag.objects.filter(
            name="power_outage_calendar_v2", everyone=True
        ).exists()
    except Exception:
        return False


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

        self._record_outage_event()

    def _record_outage_event(self):
        """Create or close a PowerOutageEvent when the waffle flag is active."""
        if not _is_outage_tracking_enabled():
            return

        try:
            now = timezone.now()
            if not self.is_on:
                PowerOutageEvent.objects.create(started_at=now)
            else:
                event = PowerOutageEvent.objects.filter(
                    ended_at__isnull=True
                ).order_by("-started_at").first()
                if event:
                    event.ended_at = now
                    event.save(update_fields=["ended_at"])
        except Exception as e:
            logger.error(f"Failed to record outage event: {e}")


class PowerOutageEvent(models.Model):
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Power Outage Event"
        verbose_name_plural = "Power Outage Events"
        ordering = ["-started_at"]

    def __str__(self):
        end = self.ended_at or "ongoing"
        return f"Outage {self.started_at} → {end}"

    @property
    def duration(self):
        end = self.ended_at or timezone.now()
        return end - self.started_at

    @property
    def is_ongoing(self):
        return self.ended_at is None