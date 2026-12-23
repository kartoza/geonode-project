import io
import zipfile

from django.contrib.auth import get_user_model
from django_user_agents.utils import get_user_agent
from django.test import RequestFactory, TestCase

from . import views
from .models import Emergency


def make_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return io.BytesIO(buf.getvalue())


class UploadGuidanceTests(TestCase):
    url = "/mapaction/upload/"
    # GeoNode's session middleware logs test-client sessions out, so the view is called directly

    def setUp(self):
        self.staff = get_user_model().objects.create_user("ma-staff", password="x", is_staff=True)

    def call(self, request, code=None):
        request.user = self.staff
        request.user_agent = get_user_agent(request)
        r = views.product_upload(request, code)
        return r

    def post(self, files, name="p.zip", code=None):
        f = make_zip(files)
        f.name = name
        return self.call(RequestFactory().post(self.url, {"zip": f, "check_only": "1"}), code)

    def test_guidance_renders(self):
        r = self.call(RequestFactory().get(self.url))
        self.assertContains(r, 'id="zip-guide"')
        for field in ("operationID", "mapNumber", "versionNumber", "access", "pdffilename", "glideno", "language-iso2"):
            self.assertContains(r, field)
        self.assertContains(r, 'href="#zip-guide"')

    def test_zip_without_xml(self):
        r = self.post({"a.pdf": b"x"})
        self.assertContains(r, "no XML file")
        self.assertContains(r, 'href="#zip-guide"')

    def test_xml_without_mapdata(self):
        r = self.post({"a.xml": "<mapdoc></mapdoc>", "a.pdf": b"x"})
        self.assertContains(r, "has no &lt;mapdata&gt; element")
        self.assertContains(r, 'href="#zip-guide"')

    def test_xml_not_well_formed(self):
        r = self.post({"a.xml": "<mapdoc>", "a.pdf": b"x"})
        self.assertContains(r, "not well-formed")

    def test_zip_without_pdf(self):
        xml = "<mapdoc><mapdata><operationID>2026-xyz-001</operationID><mapNumber>MA1</mapNumber></mapdata></mapdoc>"
        r = self.post({"a.xml": xml})
        self.assertContains(r, "no PDF or JPG")
        self.assertContains(r, 'href="#zip-guide"')

    def test_guidance_says_response(self):
        r = self.call(RequestFactory().get(self.url))
        self.assertContains(r, "The XML decides the response, map number and version")
        self.assertContains(r, "The response code, for example")
        self.assertNotContains(r, "the emergency")
        self.assertNotContains(r, "The emergency")

    def test_zip_without_response_code(self):
        Emergency.objects.create(code="2026-xyz-001", title="Test response")
        xml = "<mapdoc><mapdata><mapNumber>MA1</mapNumber></mapdata></mapdoc>"
        r = self.post({"a.xml": xml, "a.pdf": b"x"}, code="2026-xyz-001")
        self.assertContains(r, "this ZIP belongs to no response, not 2026-xyz-001")
