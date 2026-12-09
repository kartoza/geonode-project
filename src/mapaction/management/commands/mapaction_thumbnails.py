"""Rebuild map thumbnails so they show the whole page. Dry run unless --apply.

  mapaction_thumbnails [document_id ...] [--apply]
"""
from django.core.management.base import BaseCommand

from mapaction import thumbnails
from mapaction.models import MapVersion


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument("document_ids", nargs="*", type=int)
        parser.add_argument("--apply", action="store_true")

    def handle(self, **o):
        qs = MapVersion.objects.select_related("resource").order_by("pk")
        if o["document_ids"]:
            qs = qs.filter(resource_id__in=o["document_ids"])
        counts = {"rebuilt": 0, "missing file": 0, "not renderable": 0}
        for mv in qs.iterator():
            doc = mv.resource.get_real_instance()
            path = thumbnails.stored_path(doc)
            if not path or not path.exists():
                status = "missing file"
            elif path.suffix.lower() not in (".pdf", *thumbnails.RASTER_SUFFIXES):
                status = "not renderable"
            else:
                status = "rebuilt" if o["apply"] else "would rebuild"
                if o["apply"]:
                    thumbnails.set_full_thumbnail(doc, path)
            counts[status] = counts.get(status, 0) + 1
            self.stdout.write(f"{doc.pk}\t{status}\t{mv}")
        self.stdout.write(", ".join(f"{k}: {v}" for k, v in counts.items() if v))
