from django.test import SimpleTestCase

from .models import MapFile, page_labels, page_set

TRIO = [f"MA021-v04-Health_Facility_Damage_ddp_{d}.pdf" for d in ("GrandAnse", "Nippes", "Sud")]


def _file(role, filename, label=None, primary=False, size=1000):
    return MapFile(role=role, label=label or filename, filename=filename, is_primary=primary, size=size)


def _trio():
    first, *rest = TRIO
    return [_file("pdf", first, "PDF", primary=True)] + [_file("sheet", n, n[:-4]) for n in rest]


class PageLabelsTests(SimpleTestCase):
    def test_department_names(self):
        self.assertEqual(page_labels(TRIO), ["GrandAnse", "Nippes", "Sud"])

    def test_single_name_keeps_its_stem(self):
        self.assertEqual(page_labels(["MA021_Some_Map.pdf"]), ["MA021 Some Map"])

    def test_shared_suffix_is_cut(self):
        names = ["MA460_Areas_GTS_001-300dpi.pdf", "MA460_Areas_GTS_002-300dpi.pdf"]
        self.assertEqual(page_labels(names), ["001", "002"])

    def test_underscores_become_spaces(self):
        names = ["Map_North_East.pdf", "Map_South_West.pdf"]
        self.assertEqual(page_labels(names), ["North East", "South West"])

    def test_words_are_not_split(self):
        self.assertEqual(page_labels(["Map_Nippes.pdf", "Map_Nord.pdf"]), ["Nippes", "Nord"])


class PageSetTests(SimpleTestCase):
    def test_map_series(self):
        pages = page_set(_trio(), "mapseries")
        self.assertEqual([f.filename for f in pages], TRIO)
        self.assertTrue(pages[0].is_primary)
        self.assertEqual([f.page_label for f in pages], ["GrandAnse", "Nippes", "Sud"])

    def test_demoted_pdfs_without_a_product_type(self):
        self.assertEqual(len(page_set(_trio(), "")), 3)

    def test_atlas_sheets_are_not_pages(self):
        files = [_file("pdf", "MA001-mapbook-v1.pdf", "PDF", primary=True),
                 _file("sheet", "MA001-mapbook-Gaza_MZ02-300dpi.pdf", "Gaza (MZ02)")]
        self.assertEqual(page_set(files, "atlas"), [])

    def test_primary_only(self):
        self.assertEqual(page_set([_file("pdf", TRIO[0], "PDF", primary=True)], "mapseries"), [])
