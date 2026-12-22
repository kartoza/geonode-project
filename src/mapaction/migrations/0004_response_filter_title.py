from django.db import migrations


def rename(apps, old, new):
    # A title changed by staff is kept: only the old default is renamed.
    Thesaurus = apps.get_model("base", "Thesaurus")
    Thesaurus.objects.filter(identifier="mapaction-emergency", title=old).update(title=new)


def forward(apps, schema_editor):
    rename(apps, "Emergency", "Response")


def backward(apps, schema_editor):
    rename(apps, "Response", "Emergency")


class Migration(migrations.Migration):

    dependencies = [
        ("mapaction", "0003_hide_product_type_filter"),
    ]

    operations = [
        migrations.RunPython(forward, backward),
    ]
