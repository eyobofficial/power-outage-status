from django.db import migrations


def create_waffle_flag(apps, schema_editor):
    Flag = apps.get_model("waffle", "Flag")
    Flag.objects.get_or_create(
        name="power_outage_calendar_v2",
        defaults={"everyone": None, "note": "Gates v2 outage calendar and statistics views"},
    )


def remove_waffle_flag(apps, schema_editor):
    Flag = apps.get_model("waffle", "Flag")
    Flag.objects.filter(name="power_outage_calendar_v2").delete()


class Migration(migrations.Migration):

    dependencies = [
        ("power", "0002_poweroutageevent"),
        ("waffle", "0004_update_everyone_nullbooleanfield"),
    ]

    operations = [
        migrations.RunPython(create_waffle_flag, remove_waffle_flag),
    ]
