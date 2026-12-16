"""Thumbnails that show the whole page. GeoNode's fit crops from the top edge and cuts a landscape A3 map in half."""
import io
import logging
from pathlib import Path

import fitz
from django.conf import settings
from PIL import Image

from geonode.assets.handlers import asset_handler_registry
from geonode.assets.utils import get_default_asset
from geonode.resource.manager import resource_manager

RASTER_SUFFIXES = {".jpg", ".jpeg", ".png"}

logger = logging.getLogger(__name__)


def letterbox(image, **kwargs):
    """Fits the whole image into the thumbnail box. GeoNode's centering argument is ignored."""
    size = (settings.THUMBNAIL_SIZE["width"], settings.THUMBNAIL_SIZE["height"])
    image = image.convert("RGB")
    image.thumbnail(size, Image.LANCZOS)
    canvas = Image.new("RGB", size, "white")
    canvas.paste(image, ((size[0] - image.width) // 2, (size[1] - image.height) // 2))
    return canvas


def render_first_page(path: Path) -> bytes | None:
    suffix = Path(path).suffix.lower()
    if suffix == ".pdf":
        with fitz.open(path) as pdf:
            return pdf[0].get_pixmap(matrix=fitz.Matrix(2.0, 2.0)).tobytes("png")
    if suffix in RASTER_SUFFIXES:
        with Image.open(path) as image, io.BytesIO() as out:
            image.save(out, format="PNG")
            return out.getvalue()
    return None


def stored_path(doc) -> Path | None:
    asset = get_default_asset(doc)
    if not asset:
        return None
    storage = asset_handler_registry.get_handler(asset).get_storage_manager(asset)
    return Path(storage.path(asset.location[0]))


def set_full_thumbnail(doc, path: Path) -> bool:
    try:
        content = render_first_page(path)
    except Exception as e:  # a damaged file must not fail the load
        logger.warning(f"Could not render {path} for a thumbnail: {e}")
        content = None
    if content is None:
        resource_manager.set_thumbnail(doc.uuid, instance=doc, overwrite=False)
        return False
    resource_manager.set_thumbnail(doc.uuid, instance=doc, thumbnail=content, thumbnail_algorithm=letterbox)
    return True
