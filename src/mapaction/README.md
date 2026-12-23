# mapaction: MapAction's maps on GeoNode

A Django app on top of `kartoza_geonode` (branch `4.4.x-mapaction`, from `4.4.x-geohosting`). It keeps
GeoNode's own models: every map version is a GeoNode **Document** (`ResourceBase`). The app adds the
MapAction structure around it:

| Model | What it is |
|---|---|
| `Emergency` | An operation (CKAN event group), e.g. `2026-npl-001`, with GLIDE, hazard and countries |
| `MapSeries` | One map number in one emergency, e.g. MA027 |
| `MapVersion` | One version of that map; one-to-one with its GeoNode Document; `is_latest` |
| `MapFile` | The files of a version: PDF, JPG, atlas sheets, ZIP, with size and checksum |

Older versions stay reachable by link but are not listed (`advertised=False`); each points to the
newer one with a GeoNode `LinkedResource`.

## What it adds to the site

- `/mapaction/emergencies/` (Responses map): map and timeline of emergencies, each with its latest maps and downloads
- `/mapaction/emergencies/<code>/upload/` and `/mapaction/upload/`: upload ArcGIS add-on product ZIPs
  (staff or users with `base.add_resourcebase`). The page explains the ZIP and XML fields (`#zip-guide`) and is
  the target of the catalogue's "New" button (set in `_geonode_config.html`)
- Catalogue filters for Response, Country, Hazard, Theme, Product type, and Language (thesauri + `FACET_PROVIDERS`);
  counts skip superseded map versions, matching the resource list
  (`mapaction/facets.py`: the Response list is newest first, by the date of the emergency's earliest map;
  Country, Hazard, Theme, Product type, and Language lists are A to Z)
  (a small script reloads the catalogue when the URL changes a filter other than the map extent, as the client
  then shows no labels)
- Map, Downloads, and Versions tabs on the document page (via `_geonode_config.html` and a `mapaction`
  field on the v2 API). Map series list every page by name, on the document's Downloads tab and the
  emergency page.
- MapAction header, footer, and colours. The app's `templates/geonode-mapstore-client/` replace the Kartoza
  snippets with the same names (`apps.py` moves this app's templates first), so no Kartoza file is edited.

## Deploying

No new Python packages. After the image is built:

```bash
python manage.py migrate                 # mapaction 0001, 0002
python manage.py mapaction_setup         # thesauri + the "mapaction" service account
python manage.py mapaction_theme         # home-page banner (GeoNode theme)
```

Settings (in `kartoza_geonode/settings.py`, env-overridable): `MAPACTION_SERVICE_USERNAME` (default `mapaction`),
`MAPACTION_CONTACT_EMAIL` (default `geonode@mapaction.org`), `MAPACTION_HIDE_SUPERSEDED` (default `True`).
Map files are stored under `MEDIA_ROOT/mapaction/`.

## Loading data

```bash
python manage.py mapaction_sync_emergencies --mirror /path/to/ckan-mirror
python manage.py mapaction_import_ckan --mirror /path/to/ckan-mirror [--shard 1/4] --apply   # dry run without --apply
python manage.py mapaction_import_zip product.zip [--apply]
python manage.py mapaction_apply_permissions             # Public -> anyone; others -> signed-in users
python manage.py mapaction_purge --emergency <code> [--apply]
python manage.py mapaction_fix_extents [--emergency <code>] [--apply]   # recompute extents of loaded maps, dry run without --apply
python manage.py mapaction_fix_dates [--mirror <ckan-mirror>] [--emergency <code>] [--apply]   # date maps with no createdate from `date`, `Created` or CKAN's metadata_created instead of the load day
python manage.py mapaction_fix_emergencies events.json [--emergency <code>] [--apply]   # fill missing emergency titles, descriptions and icons from a CKAN event list
python manage.py mapaction_thumbnails [document_id ...] [--apply]   # rebuild thumbnails to show the whole page
```

Product ZIPs carry only the emergency code, so an emergency first created by a ZIP shows its code as the title. To fix
that without a shell, open Emergencies > **Update CKAN events** in the admin and upload the event list as JSON. Preview
lists the changes, Update saves them, and values staff have entered are kept. The file is not stored. It holds a list of
events, or the CKAN answer that contains one:

```json
[{"name": "<emergency code>", "title": "...", "description": "...", "image_display_url": "https://..."}]
```

CKAN serves it from `/api/3/action/group_list?type=event&all_fields=true`, 25 events at a time (`&offset=25`, ...). Upload
the pages one by one or join them into one list.

A CKAN package with no event group gets its emergency from the code at the start of its name (`2024-grd-001-ma018-v4`), else from a GLIDE number used by exactly one known event; the rest are grouped per country as "maps without an emergency".

## Map extents

The catalogue's extent filter matches the extent of each document, set at load time from the first source that works:

1. The `xmin/xmax/ymin/ymax` fields of the product XML. Degrees are taken as they are; UTM ("UTM Zone 36 S") and
   Web Mercator corners are converted to longitude/latitude. Any other projection is not understood and is skipped.
   Many CKAN records label degrees with a UTM projection; when all four values fit degrees they are read as degrees.
   An XML extent is dropped in favour of the extent of the map's countries when it does not overlap them, or when it
   is wider than 180 or taller than 90 degrees (older export tools wrote about the whole world, -180..180 by -89..85.65,
   for country maps). Both rules apply only when the map has countries with a box; the size rule also needs that box to
   be smaller than those limits and not to cross the antimeridian, so a Fiji map keeps its world-wide band.
2. The combined extent of the map's countries (GeoNode regions), with a warning in the load report.
3. The whole world, as a last resort. It is always written, so a new version never keeps the extent of the one it replaces.

`mapaction_fix_extents` redoes this for maps already loaded, from the XML fields kept in each version's metadata. It lists
every map whose extent changes (old, new, and which source: xml, countries or world) and only saves them with `--apply`.
It also catches maps loaded earlier with a point extent from UTM-labelled degrees.

## Running the commands without shell access

All commands above except `mapaction_fix_emergencies` (use its admin page) are listed in `MANAGEMENT_COMMANDS_EXPOSED_OVER_HTTP`, so a GeoNode administrator can run them
through the management API instead of a shell in the container:

```bash
# what a command accepts
curl -u admin:<password> https://<site>/api/v2/management/commands/mapaction_apply_permissions/

# run it
curl -u admin:<password> -H 'Content-Type: application/json' \
     -X POST https://<site>/api/v2/management/commands/mapaction_apply_permissions/jobs/ \
     -d '{"args": [], "kwargs": {}, "autostart": true}'

# follow the job
curl -u admin:<password> https://<site>/api/v2/management/jobs/<id>/status/
```

Options go in `args` as on the command line, for example `{"args": ["--emergency", "<code>", "--apply"]}`.
Paths (`--mirror`, the ZIP files) are paths inside the container. The import, purge and thumbnail commands stay a dry run
until `--apply` is passed. A long `mapaction_thumbnails` run can be split by passing document ids, for example
`{"args": ["101", "102", "--apply"]}`.
