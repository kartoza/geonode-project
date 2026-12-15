from types import SimpleNamespace

from django.test import SimpleTestCase

from mapaction import extract, services


def region(x0, y0, x1, y1):
    return SimpleNamespace(bbox_x0=x0, bbox_y0=y0, bbox_x1=x1, bbox_y1=y1)


class ExtentTests(SimpleTestCase):
    def test_degrees(self):
        md = {"xmin": "10.5", "xmax": "12", "ymin": "-3", "ymax": "-1.5", "proj": "GCS_WGS_1984"}
        self.assertEqual(extract.extent(md), ([10.5, -3.0, 12.0, -1.5], ""))

    def test_utm(self):
        md = {"xmin": "166021", "xmax": "500000", "ymin": "0", "ymax": "1000000", "proj": "WGS_1984_UTM_Zone_36N"}
        box, why = extract.extent(md)
        self.assertEqual(why, "")
        self.assertAlmostEqual(box[2], 33.0, places=3)
        self.assertAlmostEqual(box[0], 30.0, delta=0.1)

    def test_web_mercator(self):
        md = {"xmin": "0", "xmax": "1113194.9079", "ymin": "0", "ymax": "1118889.9748",
              "proj": "WGS_1984_Web_Mercator_Auxiliary_Sphere"}
        box, why = extract.extent(md)
        self.assertEqual(why, "")
        for got, want in zip(box, [0, 0, 10, 10]):
            self.assertAlmostEqual(got, want, places=3)

    def test_web_mercator_by_code(self):
        md = {"xmin": "-20037508", "xmax": "20037508", "ymin": "-1000", "ymax": "1000", "proj": "EPSG:3857"}
        box, why = extract.extent(md)
        self.assertEqual(why, "")
        self.assertAlmostEqual(box[0], -180, places=3)

    def test_missing(self):
        self.assertEqual(extract.extent({"proj": "GCS_WGS_1984"}), (None, "no extent"))

    def test_unknown_projection(self):
        md = {"xmin": "500000", "xmax": "600000", "ymin": "100000", "ymax": "200000", "proj": "Lambert"}
        box, why = extract.extent(md)
        self.assertIsNone(box)
        self.assertIn("projection not understood", why)


class FallbackExtentTests(SimpleTestCase):
    def test_union(self):
        self.assertEqual(services.fallback_extent([region(0, 0, 10, 10), region(5, -5, 20, 8)]), [0.0, -5.0, 20.0, 10.0])

    def test_skips_regions_without_bbox(self):
        self.assertEqual(services.fallback_extent([region(None, None, None, None), region(1, 2, 3, 4)]), [1.0, 2.0, 3.0, 4.0])

    def test_empty(self):
        self.assertIsNone(services.fallback_extent([]))
        self.assertIsNone(services.fallback_extent([region(None, None, None, None)]))
