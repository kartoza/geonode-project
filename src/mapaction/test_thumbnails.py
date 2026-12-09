import io
import tempfile
from pathlib import Path
from unittest import mock

import fitz
from django.test import SimpleTestCase, override_settings
from PIL import Image

from geonode.base.models import ThumbnailAlgorithms
from mapaction import thumbnails

SIZE = {"width": 500, "height": 200}


def a3_pdf(path: Path) -> Path:
    pdf = fitz.open()
    page = pdf.new_page(width=1190, height=842)
    page.draw_rect(fitz.Rect(0, 800, 1190, 842), color=(1, 0, 0), fill=(1, 0, 0))
    pdf.save(path)
    return path


def has_red(image, rows):
    px = image.convert("RGB").load()
    return any(px[x, y][0] > 200 and px[x, y][1] < 60 for y in rows for x in range(image.width))


@override_settings(THUMBNAIL_SIZE=SIZE)
class LetterboxTests(SimpleTestCase):
    def test_same_ratio_fills_the_box_and_ignores_centering(self):
        out = thumbnails.letterbox(Image.new("RGB", (1000, 400), "black"), centering=(0.0, 0.0))
        self.assertEqual(out.size, (500, 200))
        self.assertEqual(out.getpixel((2, 2)), (0, 0, 0))
        self.assertEqual(out.getpixel((497, 197)), (0, 0, 0))

    def test_landscape_is_padded_left_and_right(self):
        out = thumbnails.letterbox(Image.new("RGB", (1000, 800), "black"))
        self.assertEqual(out.getpixel((5, 100)), (255, 255, 255))
        self.assertEqual(out.getpixel((495, 100)), (255, 255, 255))
        self.assertEqual(out.getpixel((250, 100)), (0, 0, 0))

    def test_portrait_is_padded_and_whole(self):
        out = thumbnails.letterbox(Image.new("RGB", (400, 1000), "black"))
        self.assertEqual(out.size, (500, 200))
        self.assertEqual(out.getpixel((5, 100)), (255, 255, 255))
        self.assertEqual(out.getpixel((250, 2)), (0, 0, 0))
        self.assertEqual(out.getpixel((250, 197)), (0, 0, 0))

    def test_rgba_input_gives_rgb(self):
        self.assertEqual(thumbnails.letterbox(Image.new("RGBA", (100, 100))).mode, "RGB")


@override_settings(THUMBNAIL_SIZE=SIZE)
class RenderTests(SimpleTestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def test_bottom_of_a3_page_survives_letterbox_but_not_geonode_fit(self):
        png = thumbnails.render_first_page(a3_pdf(self.dir / "map.pdf"))
        image = Image.open(io.BytesIO(png))
        self.assertTrue(has_red(thumbnails.letterbox(image), range(190, 200)))
        cropped = ThumbnailAlgorithms.fit(image, centering=(0.0, 0.0))
        self.assertFalse(has_red(cropped, range(cropped.height)))

    def test_raster_image_gives_png(self):
        path = self.dir / "map.JPG"
        Image.new("RGB", (50, 30), "blue").save(path)
        self.assertEqual(Image.open(io.BytesIO(thumbnails.render_first_page(path))).size, (50, 30))

    def test_other_files_are_not_rendered(self):
        self.assertIsNone(thumbnails.render_first_page(self.dir / "atlas.zip"))


@override_settings(THUMBNAIL_SIZE=SIZE)
class SetFullThumbnailTests(SimpleTestCase):
    def test_passes_letterbox_and_bytes(self):
        doc = mock.Mock(uuid="u1")
        with mock.patch.object(thumbnails, "render_first_page", return_value=b"png"), \
                mock.patch.object(thumbnails, "resource_manager") as rm:
            self.assertTrue(thumbnails.set_full_thumbnail(doc, Path("a.pdf")))
        rm.set_thumbnail.assert_called_once_with(
            "u1", instance=doc, thumbnail=b"png", thumbnail_algorithm=thumbnails.letterbox)

    def test_falls_back_for_other_files(self):
        doc = mock.Mock(uuid="u1")
        with mock.patch.object(thumbnails, "resource_manager") as rm:
            self.assertFalse(thumbnails.set_full_thumbnail(doc, Path("a.zip")))
        rm.set_thumbnail.assert_called_once_with("u1", instance=doc, overwrite=False)

    def test_damaged_pdf_falls_back(self):
        doc = mock.Mock(uuid="u1")
        path = Path(tempfile.mkdtemp()) / "broken.pdf"
        path.write_bytes(b"not a pdf")
        with mock.patch.object(thumbnails, "resource_manager") as rm:
            self.assertFalse(thumbnails.set_full_thumbnail(doc, path))
        rm.set_thumbnail.assert_called_once_with("u1", instance=doc, overwrite=False)
