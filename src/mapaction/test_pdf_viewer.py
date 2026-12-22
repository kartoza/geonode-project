import os
import tempfile

from django.contrib.auth import get_user_model
from django.template.loader import get_template
from django.test import RequestFactory, TestCase, override_settings
from django_user_agents.utils import get_user_agent

from geonode.assets.utils import create_asset_and_link
from geonode.documents.models import Document

from .views import document_link

TITLE = "MA011 v01: Storm Track (13th February 2026)"


class DocumentLinkTests(TestCase):
    # GeoNode's session middleware logs test-client sessions out, so the view is called directly

    def setUp(self):
        self.owner = get_user_model().objects.create_user("ma-owner", password="x")
        self.doc = self.make_document(TITLE)

    def make_document(self, title):
        doc = Document.objects.create(owner=self.owner, title=title, resource_type="document", extension="pdf")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = os.path.join(tmp.name, "stored.pdf")
        with open(path, "wb") as f:
            f.write(b"%PDF-1.4\n")
        create_asset_and_link(doc, self.owner, [path], clone_files=True)
        doc.set_default_permissions(owner=self.owner)
        return doc

    def call(self, method="get", doc=None, user=None):
        doc = doc or self.doc
        request = getattr(RequestFactory(), method)(f"/documents/{doc.pk}/link")
        request.user = user or self.owner
        request.user_agent = get_user_agent(request)
        response = document_link(request, str(doc.pk))
        # response.close() would fire request_finished and drop the test's database connection
        if getattr(response, "file_to_stream", None):
            self.addCleanup(response.file_to_stream.close)
        return response

    def test_get_and_head_are_inline_with_the_title_as_filename(self):
        for method in ("get", "head"):
            r = self.call(method)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r["Content-Type"], "application/pdf")
            self.assertEqual(r["Content-Disposition"],
                             'inline; filename="MA011 v01 - Storm Track (13th February 2026).pdf"')

    def test_accented_title(self):
        r = self.call(doc=self.make_document("Inondation à Léogâne"))
        self.assertEqual(r["Content-Disposition"],
                         "inline; filename*=utf-8''Inondation%20%C3%A0%20L%C3%A9og%C3%A2ne.pdf")

    def test_frame_options(self):
        with override_settings(X_FRAME_OPTIONS="DENY"):
            for method in ("get", "head"):
                self.assertEqual(self.call(method)["X-Frame-Options"], "SAMEORIGIN")
        with override_settings(X_FRAME_OPTIONS="SAMEORIGIN"):
            self.assertFalse(self.call().has_header("X-Frame-Options"))

    def test_no_download_permission(self):
        stranger = get_user_model().objects.create_user("ma-stranger", password="x")
        self.doc.set_permissions({"users": {}, "groups": {}})
        self.assertEqual(self.call(user=stranger).status_code, 401)

    def test_config_template_has_the_viewer_script(self):
        source = get_template("geonode-mapstore-client/_geonode_config.html").template.source
        self.assertIn("iframe.gn-pdf-viewer", source)
