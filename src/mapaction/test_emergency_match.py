import pathlib

from django.test import SimpleTestCase

from mapaction import extract

ROOT = pathlib.Path("/nonexistent")


def pkg(name, groups=(), glide="", title="A map"):
    extras = [{"key": "glideno", "value": glide}] if glide else []
    return {"name": name, "title": title, "groups": list(groups), "extras": extras, "resources": []}


def event(code, title="Cyclone Gamma"):
    return {"type": "event", "name": code, "title": title, "description": "About it", "image_display_url": "http://x/i.png"}


CUBA = {"type": "location", "name": "cub", "title": "Cuba"}


class EmergencyMatchTests(SimpleTestCase):
    def index(self, *packages):
        return extract.emergency_index(list(packages))

    def test_event_group_wins(self):
        p = extract.from_ckan(pkg("2024-grd-001-ma001-v1", [event("2024-grd-001")], "TC-2024-000100-GRD"), ROOT, self.index())
        self.assertEqual((p.emergency_code, p.emergency_match), ("2024-grd-001", ""))
        self.assertFalse([w for w in p.warnings if "emergency" in w])

    def test_code_in_name_known_event(self):
        known = pkg("2024-grd-001-ma001-v1", [event("2024-grd-001", "Hurricane Beryl")])
        p = extract.from_ckan(pkg("2024-grd-001-ma018-v4"), ROOT, self.index(known))
        self.assertEqual((p.emergency_code, p.emergency_title, p.emergency_match), ("2024-grd-001", "Hurricane Beryl", "name"))
        self.assertEqual((p.emergency_description, p.emergency_image), ("About it", "http://x/i.png"))
        self.assertEqual(p.warnings[0], "no emergency group in CKAN; emergency 2024-grd-001 taken from the package name")
        self.assertEqual(p.country_iso3, "GRD")

    def test_code_in_name_unknown_event(self):
        p = extract.from_ckan(pkg("2025-cub-001-ma002-v1", [CUBA], "TC-2025-000196-JAM"), ROOT, self.index())
        self.assertEqual((p.emergency_code, p.emergency_title, p.emergency_match), ("2025-cub-001", "Tropical cyclone: Cuba", "name"))

    def test_code_in_name_without_glide_or_place(self):
        p = extract.from_ckan(pkg("2022-png-001-ma001-v1"), ROOT, None)
        self.assertEqual((p.emergency_code, p.emergency_title), ("2022-png-001", "2022-png-001"))

    def test_deleted_suffix(self):
        p = extract.from_ckan(pkg("2021-hti-001-ma005-v1-deleted"), ROOT, None)
        self.assertEqual((p.emergency_code, p.emergency_match), ("2021-hti-001", "name"))

    def test_glide_unique_match(self):
        known = pkg("2017-mdg-001-ma001-v1", [event("2017-mdg-001", "Cyclone Enawo")], "TC-2017-000306-MDG")
        p = extract.from_ckan(pkg("madagascar-2017-ma013-v1", glide="TC-2017-000306-MDG"), ROOT, self.index(known))
        self.assertEqual((p.emergency_code, p.emergency_title, p.emergency_match), ("2017-mdg-001", "Cyclone Enawo", "glide"))
        self.assertEqual(p.warnings[0], "no emergency group in CKAN; matched to 2017-mdg-001 by GLIDE TC-2017-000306-MDG")

    def test_glide_shared_by_two_events(self):
        a = pkg("a-ma001-v1", [event("2025-jam-001")], "TC-2025-000196-JAM")
        b = pkg("b-ma001-v1", [event("2025-xyz-001")], "TC-2025-000196-JAM")
        p = extract.from_ckan(pkg("cuba-ma003-v1", [CUBA], "TC-2025-000196-JAM"), ROOT, self.index(a, b))
        self.assertEqual((p.emergency_code, p.emergency_title, p.emergency_match), ("cuba", "Cuba: maps without an emergency", ""))

    def test_name_beats_glide(self):
        a = pkg("a-ma001-v1", [event("2025-jam-001", "Jamaica")], "TC-2025-000196-JAM")
        p = extract.from_ckan(pkg("2025-cub-001-ma001-v1", [CUBA], "TC-2025-000196-JAM"), ROOT, self.index(a))
        self.assertEqual((p.emergency_code, p.emergency_match), ("2025-cub-001", "name"))

    def test_no_info_unchanged(self):
        p = extract.from_ckan(pkg("bdi-ma001-v1", [{"type": "location", "name": "bdi", "title": "Burundi"}]), ROOT, self.index())
        self.assertEqual((p.emergency_code, p.emergency_title, p.emergency_match), ("bdi", "Burundi: maps without an emergency", ""))
        self.assertEqual(p.warnings[0], "no emergency in CKAN; grouped as bdi")
