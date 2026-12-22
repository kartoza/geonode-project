import datetime as dt
import io
import json
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from geonode.base.models import ResourceBase
from mapaction import extract
from mapaction.models import MapSeries, MapVersion

UTC = dt.timezone.utc


class CreatedAtTests(SimpleTestCase):
    def test_createdate_wins(self):
        md = {"createdate": "2022-03-24 11:53:12", "createtime": "11:53", "timezone": "UTC+02:00",
              "date": "01/01/2000 00:00", "metadata_created": "2016-07-04T15:23:25.045361"}
        self.assertEqual(extract.created_at(md), dt.datetime(2022, 3, 24, 11, 53, tzinfo=dt.timezone(dt.timedelta(hours=2))))

    def test_zero_createdate_falls_back_to_date_field(self):
        md = {"createdate": "0000-00-00 00:00:00", "date": "14/12/2013 00:00", "metadata_created": "2016-07-04T15:23:25"}
        self.assertEqual(extract.created_at(md), dt.datetime(2013, 12, 14, tzinfo=UTC))

    def test_falls_back_to_metadata_created(self):
        md = {"createdate": "", "metadata_created": "2016-07-04T15:23:25.045361"}
        self.assertEqual(extract.created_at(md), dt.datetime(2016, 7, 4, 15, 23, 25, tzinfo=UTC))

    def test_created_extra_in_iso_form(self):
        md = {"Created": "2020-02-07"}
        self.assertEqual(extract.created_at(md), dt.datetime(2020, 2, 7, tzinfo=UTC))

    def test_created_extra_with_month_name(self):
        md = {"Created": "19 Nov 2018"}
        self.assertEqual(extract.created_at(md), dt.datetime(2018, 11, 19, tzinfo=UTC))

    def test_date_field_wins_over_created(self):
        md = {"date": "14/12/2013 00:00", "Created": "2020-02-07"}
        self.assertEqual(extract.created_at(md), dt.datetime(2013, 12, 14, tzinfo=UTC))

    def test_created_wins_over_metadata_created(self):
        md = {"Created": "2020-03-11", "metadata_created": "2016-07-04T15:23:25.045361"}
        self.assertEqual(extract.created_at(md), dt.datetime(2020, 3, 11, tzinfo=UTC))

    def test_nothing_usable(self):
        self.assertIsNone(extract.created_at({"createdate": "0000-00-00", "date": "n/a"}))

    def test_from_ckan_keeps_metadata_created(self):
        pkg = {"name": "x-ma001-v1", "metadata_created": "2016-07-04T15:23:25.045361",
               "extras": [{"key": "createdate", "value": "0000-00-00 00:00:00"}]}
        p = extract.from_ckan(pkg, Path("/nonexistent"))
        self.assertEqual(p.created, dt.datetime(2016, 7, 4, 15, 23, 25, tzinfo=UTC))
        self.assertEqual(p.metadata["metadata_created"], "2016-07-04T15:23:25.045361")

    def test_zip_without_any_date_has_none(self):
        xml = "<mapdoc><mapdata><mapNumber>MA001</mapNumber><title>t</title></mapdata></mapdoc>"
        p = extract.from_zip("a.zip", {"a.xml": xml.encode()})
        self.assertIsNone(p.created)


class FixDatesCommandTests(TestCase):
    def make(self, metadata, source_id="224-3195", map_created=None):
        doc = ResourceBase.objects.create(owner=get_user_model().objects.get_or_create(username='t')[0], title=source_id, date=dt.datetime(2026, 12, 1, tzinfo=UTC))
        series = MapSeries.objects.create(map_number=source_id)
        return MapVersion.objects.create(series=series, version=1, resource=doc, source="ckan", source_id=source_id,
                                         metadata=metadata, map_created=map_created)

    def test_dry_run_then_apply(self):
        mv = self.make({"createdate": "0000-00-00 00:00:00", "date": "14/12/2013 00:00"})
        out = io.StringIO()
        call_command("mapaction_fix_dates", stdout=out)
        self.assertIn("2026-12-01 -> 2013-12-14", out.getvalue())
        mv.refresh_from_db(), mv.resource.refresh_from_db()
        self.assertIsNone(mv.map_created)
        call_command("mapaction_fix_dates", "--apply", stdout=io.StringIO())
        mv = MapVersion.objects.get(pk=mv.pk)
        self.assertEqual(mv.map_created, dt.datetime(2013, 12, 14, tzinfo=UTC))
        self.assertEqual(mv.resource.date, dt.datetime(2013, 12, 14, tzinfo=UTC))

    def test_mirror_supplies_metadata_created(self):
        mv = self.make({"createdate": "0000-00-00 00:00:00"})
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "catalog").mkdir()
            (Path(d) / "catalog" / "packages.jsonl").write_text(
                json.dumps({"name": "224-3195", "metadata_created": "2016-07-04T15:23:25.045361"}) + "\n")
            call_command("mapaction_fix_dates", "--mirror", d, "--apply", stdout=io.StringIO())
        mv = MapVersion.objects.get(pk=mv.pk)
        self.assertEqual(mv.resource.date, dt.datetime(2016, 7, 4, 15, 23, 25, tzinfo=UTC))
        self.assertEqual(mv.metadata["metadata_created"], "2016-07-04T15:23:25.045361")

    def test_redates_from_created_without_mirror(self):
        mv = self.make({"Created": "2020-02-07"})
        call_command("mapaction_fix_dates", "--apply", stdout=io.StringIO())
        mv = MapVersion.objects.get(pk=mv.pk)
        self.assertEqual(mv.resource.date, dt.datetime(2020, 2, 7, tzinfo=UTC))

    def test_names_a_map_left_without_a_date(self):
        mv = self.make({"createdate": "0000-00-00"})
        out = io.StringIO()
        call_command("mapaction_fix_dates", "--apply", stdout=out)
        self.assertIn(f"224-3195 (document {mv.resource_id}, 224-3195): no date found, still 2026-12-01", out.getvalue())
        self.assertIn("0 of 1", out.getvalue())
        mv = MapVersion.objects.get(pk=mv.pk)
        self.assertIsNone(mv.map_created)
        self.assertEqual(mv.resource.date, dt.datetime(2026, 12, 1, tzinfo=UTC))

    def test_maps_with_their_own_date_are_left_alone(self):
        mv = self.make({"createdate": "2022-03-24"}, map_created=dt.datetime(2022, 3, 24, tzinfo=UTC))
        out = io.StringIO()
        call_command("mapaction_fix_dates", "--apply", stdout=out)
        self.assertIn("0 of 0", out.getvalue())
        self.assertEqual(ResourceBase.objects.get(pk=mv.resource_id).date, dt.datetime(2026, 12, 1, tzinfo=UTC))
