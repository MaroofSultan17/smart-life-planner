from django.db import migrations


def seed_destination_names(apps, schema_editor):
    destination = apps.get_model("trips", "Destination")
    for name in (
        "Murree",
        "Nathiagali",
        "Swat",
        "Kalam",
        "Hunza",
        "Skardu",
        "Naran",
        "Lahore",
        "Islamabad",
    ):
        destination.objects.get_or_create(name=name)


class Migration(migrations.Migration):
    dependencies = [("trips", "0001_initial")]
    operations = [migrations.RunPython(seed_destination_names, migrations.RunPython.noop)]
