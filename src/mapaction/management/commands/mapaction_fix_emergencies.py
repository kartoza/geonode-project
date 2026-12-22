"""Fill the missing title, description and icon of existing emergencies from CKAN's event list. Dry run unless --apply.

The list is a JSON file, as returned by CKAN's group_list?all_fields=true. Values already set are kept.
The admin page Emergencies > Update CKAN events runs this command on an uploaded file.

  mapaction_fix_emergencies events.json [--emergency 2026-npl-001] [--apply]
"""
import json
import pathlib

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from mapaction import services
from mapaction.models import Emergency


def read_events(path):
    """{code: event} from a list of CKAN events, or from the whole CKAN API answer around that list."""
    try:
        data = json.loads(pathlib.Path(path).read_bytes())
    except OSError as e:
        raise CommandError(f"Cannot read {path}: {e.strerror}")
    except (ValueError, RecursionError):
        raise CommandError("The file is not valid JSON")
    if isinstance(data, dict):
        data = data.get("result")
    if not isinstance(data, list) or not data or not all(isinstance(ev, dict) and ev.get("name") for ev in data):
        raise CommandError('The file is not a CKAN event list: expected a list of events, each with a "name"')
    return {str(ev["name"]): ev for ev in data}


def text(ev, *keys):
    return next((str(ev[k]).strip() for k in keys if ev.get(k)), "")


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument("events", help="JSON file with the CKAN event list")
        parser.add_argument("--emergency", action="append", default=[])
        parser.add_argument("--apply", action="store_true")

    @transaction.atomic
    def handle(self, **o):
        events = read_events(o["events"])
        qs = Emergency.objects.order_by("code")
        if o["emergency"]:
            qs = qs.filter(code__in=o["emergency"])
        changed = total = 0
        untitled = []
        for em in qs:
            total += 1
            ev = events.get(em.code, {})
            filled = services.fill_emergency(em, title=text(ev, "title", "display_name"),
                                             description=text(ev, "description"), image_url=text(ev, "image_display_url"))
            if em.title in ("", em.code):
                untitled.append(f"{em.code}: {'no title' if ev else 'not'} in the event list")
            if not filled:
                continue
            try:
                em.clean_fields(exclude=[f.name for f in em._meta.fields if f.name not in filled])
            except ValidationError as e:
                raise CommandError(f"{em.code}: {'; '.join(f'{k}: {m}' for k, v in e.message_dict.items() for m in v)}")
            changed += 1
            parts = {"title": f'title "{em.title}"', "description": "description", "image_url": "icon"}
            self.stdout.write(f"{em.code}: {', '.join(parts[a] for a in filled)}")
            if o["apply"]:
                em.keyword = services.term("mapaction-emergency", em.code, em.title or em.code)
                em.save()
        if untitled:
            self.stdout.write("Still titled with their code:")
            for line in untitled:
                self.stdout.write(f"  {line}")
        self.stdout.write(f"{changed} of {total} emergencies {'updated' if o['apply'] else 'would be updated'}")
