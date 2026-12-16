"""Ticking or unticking "Is published" (catalogue settings panel, admin, API) must change who can see the map
and which version of the series is the latest; GeoNode itself only changes the flag."""
from django.db.models.signals import post_save, pre_save

from . import services, vocab
from .models import MapVersion


def remember_published(sender, instance, **kwargs):
    instance._was_published_in_db = (
        sender.objects.filter(pk=instance.pk).values_list("is_published", flat=True).first() if instance.pk else None)


def publication_changed(sender, instance, created, **kwargs):
    before = getattr(instance, "_was_published_in_db", None)
    if created or before is None or before == instance.is_published or getattr(instance, "loading_from_mapaction", False):
        return
    mv = MapVersion.objects.filter(resource_id=instance.pk).select_related("series").first()
    if mv is None:
        return
    services.apply_permissions(instance, vocab.access_is_public(mv.metadata.get("access")))
    services.refresh_series(mv.series)


def connect():
    from geonode.documents.models import Document

    pre_save.connect(remember_published, sender=Document, dispatch_uid="mapaction-remember-published")
    post_save.connect(publication_changed, sender=Document, dispatch_uid="mapaction-publication-changed")
