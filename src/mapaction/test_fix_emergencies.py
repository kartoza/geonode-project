import io
import json
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.test import TestCase, modify_settings
from django.urls import reverse
from django.utils import translation

from geonode.base.models import ThesaurusKeywordLabel
from mapaction import extract, services
from mapaction.models import Emergency

CODE = "2026-npl-001"
TITLE = "Nepal - Flash Flood"
EVENT = {"name": CODE, "title": f" {TITLE} ", "description": "Heavy rain", "image_display_url": "https://example.org/flood.png"}


def make(code=CODE, title=None, **kwargs):
    return Emergency.objects.create(code=code, title=title or code,
                                    keyword=services.term("mapaction-emergency", code, title or code), **kwargs)


def label(em):
    return ThesaurusKeywordLabel.objects.get(keyword_id=em.keyword_id, lang="en").label


def run(*args, events=(EVENT,)):
    out = io.StringIO()
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "events.json"
        path.write_text(events if isinstance(events, str) else json.dumps(events))
        call_command("mapaction_fix_emergencies", str(path), *args, stdout=out)
    return out.getvalue()


class FixEmergenciesCommandTests(TestCase):
    def test_dry_run_writes_nothing(self):
        em = make()
        out = run()
        self.assertIn(f'{CODE}: title "{TITLE}", description, icon', out)
        self.assertIn("1 of 1 emergencies would be updated", out)
        em.refresh_from_db()
        self.assertEqual((em.title, em.description, em.image_url, label(em)), (CODE, "", "", CODE))

    def test_apply_fills_once(self):
        em = make()
        self.assertIn("1 of 1 emergencies updated", run("--apply"))
        em.refresh_from_db()
        self.assertEqual((em.title, label(em)), (TITLE, TITLE))
        self.assertTrue(em.description and em.image_url)
        self.assertIn("0 of 1 emergencies updated", run("--apply"))

    def test_links_a_missing_keyword(self):
        em = Emergency.objects.create(code=CODE, title=CODE)
        run("--apply")
        em.refresh_from_db()
        self.assertEqual(label(em), TITLE)

    def test_staff_values_are_kept(self):
        em = make(title="Staff title", description="Staff text")
        out = run("--apply")
        self.assertIn(f"{CODE}: icon", out)
        em.refresh_from_db()
        self.assertEqual((em.title, em.description, label(em)), ("Staff title", "Staff text", "Staff title"))

    def test_unknown_code_is_reported(self):
        em = make("1999-xxx-001")
        out = run("--apply")
        self.assertIn("1999-xxx-001: not in the event list", out)
        self.assertIn("0 of 1", out)
        em.refresh_from_db()
        self.assertEqual(em.title, "1999-xxx-001")

    def test_emergency_option_limits(self):
        make()
        other = make("1999-xxx-001")
        self.assertIn("1 of 1", run("--emergency", CODE, "--apply"))
        self.assertEqual(Emergency.objects.get(pk=other.pk).title, "1999-xxx-001")
        self.assertEqual(Emergency.objects.count(), 2)

    def test_whole_ckan_answer_is_accepted(self):
        em = make()
        run("--apply", events={"success": True, "result": [EVENT]})
        em.refresh_from_db()
        self.assertEqual(em.title, TITLE)

    def test_wrong_files_are_refused(self):
        for events in ("not json", [], {}, {"result": None}, ["a"], [{"title": "x"}], 5):
            with self.subTest(events=events), self.assertRaises(CommandError):
                run("--apply", events=events)

    def test_one_bad_value_saves_nothing(self):
        first, second = make("2025-aaa-001"), make()
        for bad in ({"title": "x" * 256}, {"image_display_url": "javascript:alert(1)"}):
            with self.subTest(bad=bad), self.assertRaisesMessage(CommandError, CODE):
                run("--apply", events=[{**EVENT, "name": first.code}, {**EVENT, **bad}])
            first.refresh_from_db()
            self.assertEqual(first.title, first.code)


# GeoNode's session check signs out users without a GeoServer token, which force_login does not create.
@modify_settings(MIDDLEWARE={"remove": "geonode.security.middleware.SessionControlMiddleware"})
class UpdateCkanEventsPageTests(TestCase):
    def setUp(self):
        with translation.override("en-us"):
            self.url = reverse("admin:mapaction_emergency_update_ckan_events")
            self.list_url = reverse("admin:mapaction_emergency_changelist")
        self.em = make()

    def login(self, *permissions, **kwargs):
        user = get_user_model().objects.create_user("editor", password="x", is_staff=True, **kwargs)
        user.user_permissions.set(Permission.objects.filter(codename__in=permissions, content_type__app_label="mapaction"))
        self.client.force_login(user)

    def post(self, button, content=None):
        content = json.dumps([EVENT]).encode() if content is None else content
        return self.client.post(self.url, {"file": SimpleUploadedFile("events.json", content), button: "1"})

    def title(self):
        return Emergency.objects.get(pk=self.em.pk).title

    def test_preview_then_update(self):
        self.login("view_emergency", "change_emergency")
        self.assertContains(self.client.get(self.list_url), self.url)
        self.assertContains(self.post("preview"), "Preview, nothing saved: 1 of 1 emergencies would be updated")
        self.assertEqual(self.title(), CODE)
        self.assertContains(self.post("apply"), "Done: 1 of 1 emergencies updated")
        self.assertEqual((self.title(), label(self.em)), (TITLE, TITLE))

    def test_wrong_file_shows_an_error(self):
        self.login("change_emergency")
        self.assertContains(self.post("apply", b"\xff\xfe"), "The file is not valid JSON")
        self.assertContains(self.client.post(self.url, {"apply": "1"}), "This field is required")
        self.assertEqual(self.title(), CODE)

    def test_change_permission_is_required(self):
        self.assertEqual(self.post("apply").status_code, 302)
        self.login("view_emergency")
        self.assertNotContains(self.client.get(self.list_url), self.url)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.post("apply").status_code, 403)
        self.assertEqual(self.title(), CODE)


class GetEmergencyTitleTests(TestCase):
    def load(self, title):
        xml = "<mapdoc><mapdata><mapNumber>MA001</mapNumber><title>t</title></mapdata></mapdoc>"
        product = extract.from_zip("a.zip", {"a.xml": xml.encode()})
        product.emergency_code, product.emergency_title = CODE, title
        return services.get_emergency(product, [])

    def test_code_title_is_replaced(self):
        make()
        em = self.load(TITLE)
        self.assertEqual((em.title, label(em)), (TITLE, TITLE))

    def test_real_title_is_kept(self):
        make(title="Staff title")
        em = self.load(TITLE)
        self.assertEqual((em.title, label(em)), ("Staff title", "Staff title"))
