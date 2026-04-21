import uuid

from django.core.validators import RegexValidator
from django.db import models
from django_lifecycle import LifecycleModel


class DeviceType(models.TextChoices):
    ROUTER = "router", "Router"
    TV = "tv", "TV"
    NVIDIA_SHIELD = "nvidia_shield", "NVIDIA Shield"
    LAPTOP = "laptop", "Laptop"
    PHONE = "phone", "Phone"
    IOT = "iot", "IoT"
    OTHER = "other", "Other"


MAC_ADDRESS_VALIDATOR = RegexValidator(
    regex=r"^$|^([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})$",
    message="Enter a valid MAC address (e.g. aa:bb:cc:dd:ee:ff).",
)


class Device(LifecycleModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=120, unique=True)
    device_type = models.CharField(
        max_length=32,
        choices=DeviceType.choices,
        default=DeviceType.OTHER,
    )
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    mac_address = models.CharField(
        max_length=17,
        null=True,
        blank=True,
        validators=[MAC_ADDRESS_VALIDATOR],
    )
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Device"
        verbose_name_plural = "Devices"
        ordering = ["name"]

    def __str__(self):
        return self.name
