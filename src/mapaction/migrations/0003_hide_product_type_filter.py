from django.db import migrations


def set_product_type_facet(apps, facet):
    Thesaurus = apps.get_model("base", "Thesaurus")
    Thesaurus.objects.filter(identifier="mapaction-product-type").update(facet=facet)


def hide_filter(apps, schema_editor):
    set_product_type_facet(apps, False)


def show_filter(apps, schema_editor):
    set_product_type_facet(apps, True)


class Migration(migrations.Migration):

    dependencies = [
        ("mapaction", "0002_emergency_is_current_emergency_short_label"),
        ("base", "0092_migrate and_remove_resourcebase_files"),
    ]

    operations = [
        migrations.RunPython(hide_filter, show_filter),
    ]
