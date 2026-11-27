from django.db import migrations


def seed_categories(apps, schema_editor):
    template = apps.get_model("money", "CategoryTemplate")
    for order, name in enumerate(
        ["Housing", "Food", "Transport", "Utilities", "Health", "Education", "Leisure", "Other"]
    ):
        template.objects.get_or_create(
            normalized_name=name.casefold(), defaults={"name": name, "sort_order": order}
        )


class Migration(migrations.Migration):
    dependencies = [("money", "0001_initial")]
    operations = [migrations.RunPython(seed_categories, migrations.RunPython.noop)]
