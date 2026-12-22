"""Give loaded maps without a usable createdate the date of the map instead of the day they were loaded. Dry run unless --apply.

The date comes from the fields kept in each version's metadata (createdate, then `date`, `Created`, then CKAN's metadata_created).
Versions loaded before metadata_created was kept can read it from the CKAN mirror with --mirror.

  mapaction_fix_dates [--mirror data/ckan] [--emergency 2026-mdg-001] [--apply]
"""
import json
import pathlib

from django.core.management.base import BaseCommand, CommandError

from geonode.base.models import ResourceBase
from mapaction import extract
from mapaction.models import MapVersion


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument("--mirror", help="the data/ckan directory, for metadata_created of older loads")
        parser.add_argument("--emergency", action="append", default=[])
        parser.add_argument("--apply", action="store_true")

    def handle(self, **o):
        created = {}
        if o["mirror"]:
            catalog = pathlib.Path(o["mirror"]) / "catalog" / "packages.jsonl"
            if not catalog.exists():
                raise CommandError(f"{catalog} not found")
            for line in catalog.open():
                pkg = json.loads(line)
                if pkg.get("metadata_created"):
                    created[pkg["name"]] = pkg["metadata_created"]
        # Versions whose XML date was read keep it; only those without one (map_created empty) are redated
        qs = MapVersion.objects.select_related("resource").filter(map_created__isnull=True).order_by("pk")
        if o["emergency"]:
            qs = qs.filter(series__emergency__code__in=o["emergency"])
        changed = total = 0
        for mv in qs.iterator():
            total += 1
            md = dict(mv.metadata)
            if not md.get("metadata_created") and mv.source == "ckan" and mv.source_id in created:
                md["metadata_created"] = created[mv.source_id]
            new = extract.created_at(md)
            if not new:
                self.stdout.write(f"{mv.resource.title} (document {mv.resource_id}, {mv.source_id}): "
                                  f"no date found, still {mv.resource.date:%Y-%m-%d}")
                continue
            changed += 1
            self.stdout.write(f"{mv.resource.title}: {mv.resource.date:%Y-%m-%d} -> {new:%Y-%m-%d}")
            if o["apply"]:
                mv.metadata = md
                mv.map_created = new
                mv.save()
                ResourceBase.objects.filter(pk=mv.resource_id).update(date=new)
        self.stdout.write(f"{changed} of {total} maps without a createdate {'updated' if o['apply'] else 'would be updated'}")
