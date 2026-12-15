from django.test import SimpleTestCase

from .views import download_filename


class DownloadFilenameTests(SimpleTestCase):
    def test_invalid_characters_replaced_and_title_kept_readable(self):
        self.assertEqual(download_filename("MA001 v02: Gaza overview", "/data/x/map.pdf"), "MA001 v02 - Gaza overview.pdf")
        self.assertEqual(download_filename("A/B\\C*D?", "/data/x/map.pdf"), "A-B-C-D.pdf")

    def test_empty_title_falls_back(self):
        self.assertEqual(download_filename("", "/data/x/map.pdf"), "document.pdf")
        self.assertEqual(download_filename(" . : ", "/data/x/map.pdf"), "document.pdf")
        self.assertEqual(download_filename(None, "/data/x/map.pdf"), "document.pdf")

    def test_extension_kept_from_stored_file(self):
        self.assertEqual(download_filename("Map", "/data/x/file.PNG"), "Map.PNG")
        self.assertEqual(download_filename("Map", "/data/x/noext"), "Map")
