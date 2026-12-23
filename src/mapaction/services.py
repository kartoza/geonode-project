"""Publish a Product as MapAction map version, applying the rules agreed with MapAction (17 Nov 2026):

- a map marked Public is open to anyone; anything else is for signed-in users only
- the same emergency + map number + version replaces the record (only records this code created)
- a new version gets its own record, linked to the one before; older versions stay retrievable but unlisted
- the JPG and atlas sheets are downloads of the same record ("available for download as a link from the item")
- geonode@mapaction.org is the contact; who ran the load is kept for staff only
"""
import hashlib
import logging
import shutil
import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files import File
from django.db import transaction
from django.utils.timezone import now

from geonode.assets.utils import create_asset_and_link
from geonode.base.models import LinkedResource, Region, ResourceBase, Thesaurus, ThesaurusKeyword, ThesaurusKeywordLabel
from geonode.documents.models import Document
from geonode.resource.manager import resource_manager
from geonode.resource.utils import resourcebase_post_save

from . import thumbnails, vocab
from .extract import Product
from .models import Emergency, MapFile, MapSeries, MapVersion

log = logging.getLogger(__name__)

SERVICE_USERNAME = getattr(settings, "MAPACTION_SERVICE_USERNAME", "mapaction")
SERVICE_EMAIL = getattr(settings, "MAPACTION_CONTACT_EMAIL", "geonode@mapaction.org")
HIDE_SUPERSEDED = getattr(settings, "MAPACTION_HIDE_SUPERSEDED", True)

THESAURI = {
    # identifier: (title, order, facet)  -- order places them in the catalogue's filter panel
    "mapaction-emergency": ("Response", 1, True),
    "mapaction-hazard": ("Hazard type", 3, True),
    "mapaction-theme": ("Theme", 4, True),
    "mapaction-product-type": ("Product type", 5, False),
    "mapaction-language": ("Language", 6, True),
}


# ---------------------------------------------------------------- vocabularies

def thesaurus(identifier):
    title, order, facet = THESAURI[identifier]
    t, _ = Thesaurus.objects.get_or_create(identifier=identifier, defaults={
        "title": title, "description": f"MapAction {title}", "facet": facet, "order": order, "card_min": 0, "card_max": -1})
    return t


def term(identifier, key, label):
    """A ThesaurusKeyword (the filter value) with its English label."""
    kw, _ = ThesaurusKeyword.objects.get_or_create(thesaurus=thesaurus(identifier), alt_label=key)
    ThesaurusKeywordLabel.objects.update_or_create(keyword=kw, lang="en", defaults={"label": label})
    return kw


def setup_vocabularies():
    for t in vocab.THEMES:
        term("mapaction-theme", t, t)
    for k, v in vocab.PRODUCT_TYPES.items():
        term("mapaction-product-type", k, v)
    for k, v in vocab.LANGUAGES.items():
        term("mapaction-language", k, v)
    for v in sorted(set(vocab.HAZARDS.values())):
        term("mapaction-hazard", v, v)
    return {i: thesaurus(i) for i in THESAURI}


# ---------------------------------------------------------------- accounts and permissions

def service_account():
    User = get_user_model()
    user, created = User.objects.get_or_create(username=SERVICE_USERNAME, defaults={
        "email": SERVICE_EMAIL, "first_name": "MapAction", "last_name": "", "is_active": True})
    if created:
        user.set_unusable_password()
        user.save()
    return user


VIEW_AND_DOWNLOAD = ["view_resourcebase", "download_resourcebase"]


def permission_spec(resource, is_public):
    """Agreed rule: Public -> anyone may view and download; anything else -> signed-in users only.
    Until the record is published, nobody who is signed out may see it, whatever its access.
    GeoNode's expanded form (names, not ids), keeping the owner's and managers' existing rights."""
    from guardian.utils import get_anonymous_user

    info = resource.get_self_resource().get_all_level_info()
    anonymous = get_anonymous_user()
    users = {u.username: sorted(p) for u, p in info.get("users", {}).items() if u != anonymous}
    groups = {"registered-members": VIEW_AND_DOWNLOAD}
    if is_public and resource.is_published:
        groups["anonymous"] = VIEW_AND_DOWNLOAD
    return {"users": users, "groups": groups}


def apply_permissions(resource, is_public):
    resource_manager.set_permissions(None, instance=resource, permissions=permission_spec(resource, is_public))


# ---------------------------------------------------------------- emergencies and regions

def regions_for(product: Product):
    found = []
    for name in product.countries:
        r = Region.objects.filter(name__iexact=name).first()
        if not r and "(" in name:  # "Venezuela (Bolivarian Republic of)" -> "Venezuela"
            r = Region.objects.filter(name__iexact=name.split("(")[0].strip()).first()
        if r:
            found.append(r)
    if not found and product.country_iso3:
        r = Region.objects.filter(code=product.country_iso3).first()
        if r:
            found.append(r)
    if product.countries and not found:
        product.warnings.append(f"country not matched to a GeoNode region: {', '.join(product.countries)}")
    return found


def fill_emergency(em, **values):
    """Set title, description, image_url and glide where the emergency lacks them; returns the names set. Does not save."""
    filled = []
    for attr, value in values.items():
        current = getattr(em, attr)
        if attr == "title" and current == em.code:  # a load that knew only the code used it as the title
            current = ""
            value = "" if value == em.code else value
        if value and not current:
            setattr(em, attr, value)
            filled.append(attr)
    return filled


def get_emergency(product: Product, regions):
    if not product.emergency_code:
        return None
    em, _ = Emergency.objects.get_or_create(code=product.emergency_code, defaults={"title": product.emergency_title or product.emergency_code})
    filled = fill_emergency(em, title=product.emergency_title, description=product.emergency_description,
                            image_url=product.emergency_image, glide=product.glide)
    changed = bool(filled)
    if "title" in filled and em.keyword_id:
        term("mapaction-emergency", em.code, em.title)
    if not em.hazard and em.glide:
        em.hazard, changed = vocab.hazard(em.glide), True
    if not em.source_url and product.source == "ckan":
        em.source_url, changed = f"https://maps.mapaction.org/event/{em.code}", True
    if not em.keyword_id:
        em.keyword, changed = term("mapaction-emergency", em.code, em.title), True
    if changed:
        em.save()
    if regions:
        em.countries.add(*regions)
    return em


# ---------------------------------------------------------------- files

def _materialise(f, workdir: Path) -> Path | None:
    """A local path for a ProductFile (ZIP members are written out to a temp dir)."""
    if f.path and Path(f.path).exists():
        return Path(f.path)
    if f.data is not None:
        p = workdir / f.filename
        p.write_bytes(f.data)
        return p
    return None


def _sha256(path: Path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- publish

WORLD = [-180, -90, 180, 90]


def fallback_extent(regions):
    """Union [x0, y0, x1, y1] of the regions' boxes, or None when none of them has one."""
    boxes = [(r.bbox_x0, r.bbox_y0, r.bbox_x1, r.bbox_y1) for r in regions if None not in (r.bbox_x0, r.bbox_y0, r.bbox_x1, r.bbox_y1)]
    if not boxes:
        return None
    x0, y0, x1, y1 = zip(*boxes)
    return [float(min(x0)), float(min(y0)), float(max(x1)), float(max(y1))]


def near_world(bbox):
    """True for a box wider than half the world or taller than half of it: no single country is that big."""
    return bbox[2] - bbox[0] > 180 or bbox[3] - bbox[1] > 90


def pick_extent(xml_bbox, regions):
    """(bbox, source) with source xml, countries or world.

    An XML extent is dropped for the countries' extent when it misses them or covers about the whole world.
    """
    countries = fallback_extent(regions)
    # x0 > x1 is a country across the antimeridian (Fiji): GeoNode cannot draw that box, so keep the XML
    usable = countries and countries[0] <= countries[2] and not near_world(countries)
    if xml_bbox and usable and near_world(xml_bbox):
        return countries, "countries"
    if xml_bbox and (not countries or (xml_bbox[0] <= countries[2] and countries[0] <= xml_bbox[2]
                                       and xml_bbox[1] <= countries[3] and countries[1] <= xml_bbox[3])):
        return xml_bbox, "xml"
    return (countries, "countries") if countries else (WORLD, "world")


def describe(doc: Document, product: Product, emergency, regions, owner, is_published):
    doc.title = product.display_title[:255]
    doc.abstract = product.summary or product.title
    doc.date = product.created or now()
    doc.date_type = "creation"
    if product.languages:
        doc.language = product.languages[0]
    doc.attribution = product.datasource[:2048] if product.datasource else None
    public_details = [("Scale", product.scale), ("Paper size", product.papersize), ("Location", product.location),
                      ("Donor", product.donor)]
    doc.supplemental_information = "; ".join(f"{k}: {v}" for k, v in public_details if v) or None
    doc.metadata_author = owner
    doc.poc = owner
    doc.advertised = True
    doc.is_published = is_published
    bbox, source = pick_extent(product.bbox, regions)
    names = ", ".join(r.name for r in regions)
    if source == "countries" and product.bbox and near_world(product.bbox):
        product.warnings.append(f"extent in the XML {product.bbox} covers about the whole world: using the extent of {names}")
    elif source == "countries" and product.bbox:
        product.warnings.append(f"extent in the XML {product.bbox} does not overlap {names}: using the extent of {names}")
    elif source == "countries":
        product.warnings.append(f"no usable extent in the XML: using the extent of {names}")
    # always set, so a replaced version never keeps the extent of the old one
    doc.set_bbox_polygon(bbox, "EPSG:4326")
    doc.save()
    doc.regions.set(regions)
    kws = []
    if emergency and emergency.keyword_id:
        kws.append(emergency.keyword)
    if emergency and emergency.hazard:
        kws.append(term("mapaction-hazard", emergency.hazard, emergency.hazard))
    for t in product.themes:
        kws.append(term("mapaction-theme", t, t))
    if product.product_type:
        kws.append(term("mapaction-product-type", product.product_type, vocab.PRODUCT_TYPES[product.product_type]))
    for code in product.languages:
        kws.append(term("mapaction-language", code, vocab.LANGUAGES.get(code, code)))
    doc.tkeywords.set(kws)
    # GeoNode free-text keywords: the map number helps people who know it ("MA004")
    if product.map_number.upper().startswith("MA"):
        doc.keywords.add(product.map_number.upper())


def _series_filter(product: Product):
    return {"emergency__code": product.emergency_code or None, "map_number": product.map_number} if product.emergency_code \
        else {"emergency__isnull": True, "map_number": product.map_number}


def has_series(product: Product):
    return MapSeries.objects.filter(**_series_filter(product)).exists()


def existing_version(product: Product):
    return MapVersion.objects.filter(**{f"series__{k}": v for k, v in _series_filter(product).items()},
                                     version=product.version).first()


def publish(product: Product, *, is_published, loaded_by=None, dry_run=False):
    """Create or replace one map version. Returns (MapVersion | None, action).

    is_published is the state the record ends up in. ZIP uploads pass False (a person checks the map, then ticks
    "Is published"); the CKAN migration passes True (those maps are already public on maps.mapaction.org)."""
    primary = next((f for f in product.files if f.role == "pdf"), None) or next((f for f in product.files if f.role == "jpg"), None)
    if not primary:
        return None, "skip: no PDF or JPG"
    if dry_run:
        return None, "would load"

    owner = service_account()
    regions = regions_for(product)
    workdir = Path(tempfile.mkdtemp(prefix="mapaction-"))
    try:
        with transaction.atomic():
            emergency = get_emergency(product, regions)
            series, _ = MapSeries.objects.get_or_create(emergency=emergency, map_number=product.map_number)
            existing = MapVersion.objects.filter(series=series, version=product.version).select_related("resource").first()
            action = "replaced" if existing else "created"
            primary_path = _materialise(primary, workdir)
            if not primary_path:
                return None, f"skip: {primary.filename} not available locally"

            if existing:
                # Same emergency + map number + version: replace in place (the record's URL stays the same)
                doc = existing.resource.get_real_instance()
                old_primary = existing.files.filter(is_primary=True).first()
                if not old_primary or old_primary.sha256 != _sha256(primary_path):
                    for link in doc.link_set.filter(asset__isnull=False):
                        link.asset.delete() if link.asset else None
                    create_asset_and_link(doc, owner, [str(primary_path)], clone_files=True)
                    doc.extension = primary_path.suffix.lstrip(".").lower()
                existing.files.all().delete()
                mv = existing
            else:
                doc = Document.objects.create(owner=owner, title=product.display_title[:255], resource_type="document",
                                              extension=primary_path.suffix.lstrip(".").lower(), abstract=product.summary or "",
                                              is_published=is_published, was_published=is_published)
                create_asset_and_link(doc, owner, [str(primary_path)], clone_files=True)
                mv = MapVersion(series=series, version=product.version, resource=doc.resourcebase_ptr)

            doc.loading_from_mapaction = True  # tells signals.py this save is the load itself
            describe(doc, product, emergency, regions, owner, is_published)
            mv.product_type = product.product_type
            mv.map_created = product.created
            mv.metadata = product.metadata
            mv.source, mv.source_id, mv.source_url = product.source, product.source_id, product.source_url
            mv.loaded_by = loaded_by
            mv.save()

            for order, f in enumerate(product.files):
                if f.role == "thumbnail":
                    continue  # GeoNode makes a sharper one from the PDF
                path = primary_path if f is primary else _materialise(f, workdir)
                if not path:
                    product.warnings.append(f"{f.filename}: not available locally")
                    continue
                mf = MapFile(version=mv, role=f.role, label=f.label, filename=f.filename, is_primary=f is primary,
                             size=path.stat().st_size, sha256=_sha256(path), order=order, source_url=f.url)
                if f is not primary:
                    with open(path, "rb") as fh:
                        mf.file.save(f"{series.pk}-{product.version}-{f.filename}", File(fh), save=False)
                mf.save()

        # Outside the transaction, as GeoNode's own document API does
        doc.set_missing_info()
        resourcebase_post_save(doc.get_real_instance())
        resource_manager.set_permissions(None, instance=doc, permissions=None, created=True)  # owner and defaults first
        apply_permissions(doc, product.is_public)
        thumbnails.set_full_thumbnail(doc, primary_path)
        refresh_series(series)
        return mv, action
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def refresh_series(series: MapSeries):
    """Latest = the newest published version (the newest of all while none is published). It is the one listed;
    older ones are unlisted but reachable. A version still waiting to be published stays listed so staff can find
    it; signed-out visitors cannot see it (permissions). Each version is linked to the one before."""
    versions = list(series.versions.order_by("version").select_related("resource"))
    if not versions:
        return
    latest = ([v for v in versions if v.resource.is_published] or versions)[-1]
    for v in versions:
        is_latest = v.pk == latest.pk
        if v.is_latest != is_latest:
            MapVersion.objects.filter(pk=v.pk).update(is_latest=is_latest)
        listed = is_latest or not HIDE_SUPERSEDED or not v.resource.is_published
        ResourceBase.objects.filter(pk=v.resource_id).update(advertised=listed)
    for older, newer in zip(versions, versions[1:]):
        LinkedResource.objects.get_or_create(source=newer.resource, target=older.resource, defaults={"internal": False})
