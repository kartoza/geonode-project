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

    def utm(self, x0, x1, y0, y1, proj):
        return extract.extent({"xmin": x0, "xmax": x1, "ymin": y0, "ymax": y1, "proj": proj})

    def test_utm_label_with_degrees(self):
        self.assertEqual(self.utm(-72.7, -72.6, 19.437, 19.463, "UTM 18N"), ([-72.7, 19.437, -72.6, 19.463], ""))
        self.assertEqual(self.utm(-88.48, -86.64, 15.06, 15.99, "WGS 1984 UTM Zone 16N"), ([-88.48, 15.06, -86.64, 15.99], ""))
        self.assertEqual(self.utm(44.4889, 46.6957, 31.5105, 33.935, "WGS 1984 UTM Zone 38N"), ([44.4889, 31.5105, 46.6957, 33.935], ""))

    def test_utm_label_with_degrees_southern(self):
        self.assertEqual(self.utm(43.95, 50.71, -25.48, -17.01, "WGS 1984 UTM Zone 38S"), ([43.95, -25.48, 50.71, -17.01], ""))

    def test_utm_metres_still_converted(self):
        box, why = self.utm(741448, 751991, 2150795, 2153818, "UTM 18N")
        self.assertEqual(why, "")
        for got, want in zip(box, [-72.70, 19.437, -72.60, 19.463]):
            self.assertAlmostEqual(got, want, delta=0.01)

    def test_utm_zeros(self):
        self.assertEqual(self.utm(0, 0, 0, 0, "WGS 1984 UTM Zone 58S"), (None, "empty extent"))

    def test_utm_without_zone_spans_antimeridian(self):
        self.assertEqual(self.utm(-180, 180, -19.56, -15.82, "UTM"), ([-180.0, -19.56, 180.0, -15.82], ""))


class FallbackExtentTests(SimpleTestCase):
    def test_union(self):
        self.assertEqual(services.fallback_extent([region(0, 0, 10, 10), region(5, -5, 20, 8)]), [0.0, -5.0, 20.0, 10.0])

    def test_skips_regions_without_bbox(self):
        self.assertEqual(services.fallback_extent([region(None, None, None, None), region(1, 2, 3, 4)]), [1.0, 2.0, 3.0, 4.0])

    def test_empty(self):
        self.assertIsNone(services.fallback_extent([]))
        self.assertIsNone(services.fallback_extent([region(None, None, None, None)]))


class PickExtentTests(SimpleTestCase):
    paraguay = region(-62.65, -27.6, -54.25, -19.29)

    def test_wrong_xml_replaced_by_countries(self):
        box, why = extract.extent({"xmin": "29.48", "xmax": "139.79", "ymin": "-6.52", "ymax": "67.87", "proj": "WGS_1984_UTM_Zone_21S"})
        self.assertEqual((box, why), ([29.48, -6.52, 139.79, 67.87], ""))
        self.assertEqual(services.pick_extent(box, [self.paraguay]), ([-62.65, -27.6, -54.25, -19.29], "countries"))

    def test_fiji_keeps_xml(self):
        # GeoNode's Fiji box crosses the antimeridian, so the world-wide band from the XML stays
        box, _ = extract.extent({"xmin": "-180", "xmax": "180", "ymin": "-19.56", "ymax": "-15.82", "proj": "UTM"})
        self.assertEqual(services.pick_extent(box, [region(174.866196, -21.01712, -178.203156, -12.46622)]), (box, "xml"))

    def test_world_xml_replaced_by_madagascar(self):
        box, _ = extract.extent({"xmin": "-180", "xmax": "180", "ymin": "-89", "ymax": "85.65"})
        madagascar = region(43.19138, -25.60894, 50.483799, -11.94543)
        self.assertEqual(services.pick_extent(box, [madagascar]), ([43.19138, -25.60894, 50.483799, -11.94543], "countries"))

    def test_world_xml_replaced_by_venezuela(self):
        venezuela = region(-73.374313, 0.74368, -59.803768, 12.2019)
        self.assertEqual(services.pick_extent([-180.0, -89.0, 180.0, 85.65], [venezuela]),
                         ([-73.374313, 0.74368, -59.803768, 12.2019], "countries"))

    def test_world_xml_without_regions(self):
        xml = [-180.0, -89.0, 180.0, 85.65]
        self.assertEqual(services.pick_extent(xml, []), (xml, "xml"))

    def test_world_xml_with_global_region(self):
        xml = [-180.0, -89.0, 180.0, 85.65]
        self.assertEqual(services.pick_extent(xml, [region(-180, -90, 180, 90)]), (xml, "xml"))

    def test_large_regional_xml_kept(self):
        # Southern Africa overview: wide, but within the rule's limits
        xml = [10.0, -35.0, 41.0, -8.0]
        self.assertEqual(services.pick_extent(xml, [region(16.4, -34.8, 32.9, -22.1)]), (xml, "xml"))

    def test_overlapping_xml(self):
        xml = [-60.0, -25.0, -50.0, -20.0]
        self.assertEqual(services.pick_extent(xml, [self.paraguay]), (xml, "xml"))

    def test_xml_without_regions(self):
        xml = [1.0, 2.0, 3.0, 4.0]
        self.assertEqual(services.pick_extent(xml, []), (xml, "xml"))

    def test_xml_with_regions_lacking_bbox(self):
        xml = [1.0, 2.0, 3.0, 4.0]
        self.assertEqual(services.pick_extent(xml, [region(None, None, None, None)]), (xml, "xml"))

    def test_countries_without_xml(self):
        self.assertEqual(services.pick_extent(None, [self.paraguay]), ([-62.65, -27.6, -54.25, -19.29], "countries"))

    def test_world(self):
        self.assertEqual(services.pick_extent(None, []), (services.WORLD, "world"))
