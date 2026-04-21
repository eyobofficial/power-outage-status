from django.db import migrations

SHIELD_SLUG = "nvidia-shield"
SHIELD_IP = "192.168.1.88"


def create_nvidia_shield(apps, schema_editor):
    Device = apps.get_model("devices", "Device")
    Device.objects.update_or_create(
        slug=SHIELD_SLUG,
        defaults={
            "name": "NVIDIA Shield",
            "device_type": "nvidia_shield",
            "ip_address": SHIELD_IP,
            "description": "Living-room Shield Pro. Auto-slept on power restore.",
            "is_active": True,
        },
    )


def delete_nvidia_shield(apps, schema_editor):
    Device = apps.get_model("devices", "Device")
    Device.objects.filter(slug=SHIELD_SLUG).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("devices", "0002_alter_device_slug"),
    ]

    operations = [
        migrations.RunPython(create_nvidia_shield, delete_nvidia_shield),
    ]
