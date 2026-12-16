import json
import pathlib
import tempfile
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import RequestFactory, SimpleTestCase, TestCase
from guardian.utils import get_anonymous_user

from geonode.base.models import ResourceBase
from geonode.documents.models import Document

from . import services
from .views import product_upload
from .extract import Product
from .models import MapSeries, MapVersion


def stub_resource(is_published):
    resource = mock.Mock(is_published=is_published)
    resource.get_self_resource.return_value.get_all_level_info.return_value = {"users": {}}
    return resource


class PermissionSpecTests(SimpleTestCase):
    def test_public_and_published_is_open_to_anonymous(self):
        with mock.patch("guardian.utils.get_anonymous_user", return_value=object()):
            spec = services.permission_spec(stub_resource(True), True)
        self.assertIn("anonymous", spec["groups"])

    def test_public_but_unpublished_is_signed_in_only(self):
        with mock.patch("guardian.utils.get_anonymous_user", return_value=object()):
            spec = services.permission_spec(stub_resource(False), True)
        self.assertEqual(list(spec["groups"]), ["registered-members"])

    def test_not_public_stays_signed_in_only_when_published(self):
        with mock.patch("guardian.utils.get_anonymous_user", return_value=object()):
            spec = services.permission_spec(stub_resource(True), False)
        self.assertEqual(list(spec["groups"]), ["registered-members"])


class CallersChoosePublicationTests(TestCase):
    def test_zip_upload_page_loads_unpublished(self):
        user = get_user_model().objects.create_user("staff", password="x", is_staff=True)
        request = RequestFactory().post("/mapaction/upload/", {"zip": _zip_file()})
        request.user = user
        product = Product(source="zip", source_id="a.zip")
        with mock.patch("mapaction.views.extract.read_zip_products", return_value=[("a.zip", {})]), \
                mock.patch("mapaction.views.extract.from_zip", return_value=product), \
                mock.patch("mapaction.views.services.existing_version", return_value=None), \
                mock.patch("mapaction.views.services.publish", return_value=(None, "created")) as publish:
            with mock.patch("mapaction.views.render"):
                product_upload(request)
        self.assertIs(publish.call_args.kwargs["is_published"], False)

    def test_import_zip_command_loads_unpublished(self):
        with mock.patch("mapaction.management.commands.mapaction_import_zip.read_products", return_value=[("a.zip", {})]), \
                mock.patch("mapaction.management.commands.mapaction_import_zip.extract.from_zip", return_value=Product(source="zip", source_id="a.zip")), \
                mock.patch("mapaction.management.commands.mapaction_import_zip.services.publish", return_value=(None, "created")) as publish:
            call_command("mapaction_import_zip", "a.zip", "--apply", stdout=mock.Mock())
        self.assertIs(publish.call_args.kwargs["is_published"], False)

    def test_ckan_import_keeps_publishing(self):
        with tempfile.TemporaryDirectory() as root:
            catalog = pathlib.Path(root, "catalog")
            catalog.mkdir()
            (catalog / "packages.jsonl").write_text(json.dumps({"name": "p1", "version": "1"}) + "\n")
            with mock.patch("mapaction.management.commands.mapaction_import_ckan.extract.from_ckan", return_value=Product(source="ckan", source_id="p1")), \
                    mock.patch("mapaction.management.commands.mapaction_import_ckan.services.publish", return_value=(None, "created")) as publish:
                call_command("mapaction_import_ckan", "--mirror", root, "--apply", stdout=mock.Mock())
        self.assertIs(publish.call_args.kwargs["is_published"], True)


def _zip_file():
    import io
    import zipfile

    from django.core.files.uploadedfile import SimpleUploadedFile

    buf = io.BytesIO()
    zipfile.ZipFile(buf, "w").close()
    return SimpleUploadedFile("a.zip", buf.getvalue())


class PublicationTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user("mapaction", password="x")
        self.series = MapSeries.objects.create(emergency=None, map_number="MA900")

    def version(self, number, published, access="Public"):
        doc = Document.objects.create(owner=self.owner, title=f"v{number}", resource_type="document", extension="pdf",
                                      is_published=published, was_published=published)
        mv = MapVersion.objects.create(series=self.series, version=number, resource=doc.resourcebase_ptr,
                                       source="zip", metadata={"access": access})
        return doc, mv

    def flags(self):
        return {mv.version: (mv.is_latest, mv.resource.advertised)
                for mv in MapVersion.objects.filter(series=self.series).select_related("resource")}

    def test_unpublished_new_version_does_not_replace_the_published_one(self):
        self.version(1, True)
        self.version(2, False)
        services.refresh_series(self.series)
        self.assertEqual(self.flags(), {1: (True, True), 2: (False, True)})

    def test_newest_is_latest_while_nothing_is_published(self):
        self.version(1, False)
        self.version(2, False)
        services.refresh_series(self.series)
        self.assertEqual({v: f[0] for v, f in self.flags().items()}, {1: False, 2: True})

    def test_publishing_the_new_version_makes_it_latest_and_unlists_the_old_one(self):
        self.version(1, True)
        doc, _ = self.version(2, False)
        services.refresh_series(self.series)
        doc.is_published = True
        doc.save()
        self.assertEqual(self.flags(), {1: (False, False), 2: (True, True)})

    def test_ticking_published_opens_a_public_map_to_anonymous(self):
        doc, _ = self.version(1, False)
        services.apply_permissions(doc, True)
        anonymous = get_anonymous_user()
        self.assertFalse(doc.get_self_resource().user_can(anonymous, "view_resourcebase"))
        doc.is_published = True
        doc.save()
        self.assertTrue(ResourceBase.objects.get(pk=doc.pk).user_can(anonymous, "view_resourcebase"))

    def test_ticking_published_keeps_a_signed_in_only_map_closed_to_anonymous(self):
        doc, _ = self.version(1, False, access="Restricted")
        services.apply_permissions(doc, False)
        doc.is_published = True
        doc.save()
        self.assertFalse(ResourceBase.objects.get(pk=doc.pk).user_can(get_anonymous_user(), "view_resourcebase"))
