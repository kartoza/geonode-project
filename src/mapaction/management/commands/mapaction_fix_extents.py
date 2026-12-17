"""Recompute the extent of loaded maps: from the XML fields unless they miss the map's countries, else from the countries, else the whole world.
Also fixes maps loaded with a point extent from UTM-labelled degrees. Dry run unless --apply.

  mapaction_fix_extents [--emergency 2026-mdg-001] [--apply]
"""
from django.core.management.base import BaseCommand

from mapaction import extract, services
from mapaction.models import MapVersion


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument("--emergency", action="append", default=[])
        parser.add_argument("--apply", action="store_true")

    def handle(self, **o):
        qs = MapVersion.objects.select_related("resource").order_by("pk")
        if o["emergency"]:
            qs = qs.filter(series__emergency__code__in=o["emergency"])
        changed = total = 0
        for mv in qs.iterator():
            total += 1
            doc = mv.resource
            new, source = services.pick_extent(extract.extent(mv.metadata)[0], doc.regions.all())
            old = [round(v, 5) for v in doc.ll_bbox_polygon.extent] if doc.ll_bbox_polygon else None
            if old == [round(float(v), 5) for v in new]:
                continue
            changed += 1
            self.stdout.write(f"{doc.title}: {old} -> {new} ({source})")
            if o["apply"]:
                doc.set_bbox_polygon(new, "EPSG:4326")
                doc.save()
        self.stdout.write(f"{changed} of {total} maps {'updated' if o['apply'] else 'would be updated'}")
