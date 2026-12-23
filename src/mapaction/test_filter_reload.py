import json
import shutil
import subprocess
from unittest import skipUnless

from django.template.loader import get_template
from django.test import SimpleTestCase

# Stubs the browser, then changes the hash long after the last input in the filter panel
HARNESS = """
var listeners = {}, reloads = 0;
var location = { pathname: '/catalogue/', hash: %(old)s, reload: function() { reloads++; } };
var window = { location: location, addEventListener: function(type, fn) { listeners[type] = fn; } };
var document = { addEventListener: function() {} };
%(script)s
location.hash = %(new)s;
listeners.hashchange();
console.log(reloads);
"""


def config_source():
    return get_template("geonode-mapstore-client/_geonode_config.html").template.source


class FilterReloadTests(SimpleTestCase):

    def test_extent_is_ignored(self):
        self.assertIn("['sort', 'page', 'd', 'extent']", config_source())


@skipUnless(shutil.which("node"), "needs node to run the script")
class FilterReloadScriptTests(SimpleTestCase):

    def reloads(self, old, new):
        script = next(s for s in config_source().split("<script>") if "filterPart" in s).split("</script>")[0]
        js = HARNESS % {"old": json.dumps("#/search/?" + old), "new": json.dumps("#/search/?" + new), "script": script}
        return int(subprocess.run(["node"], input=js, capture_output=True, text=True, check=True).stdout)

    def test_changed_extent_does_not_reload(self):
        self.assertEqual(self.reloads("extent=1,2,3,4", "extent=5,6,7,8"), 0)

    def test_removed_extent_does_not_reload(self):
        self.assertEqual(self.reloads("f=a&extent=1,2,3,4", "f=a"), 0)

    def test_other_filter_from_a_link_reloads(self):
        self.assertEqual(self.reloads("f=a", "f=b"), 1)

    def test_other_filter_with_extent_reloads(self):
        self.assertEqual(self.reloads("f=a&extent=1,2,3,4", "f=b&extent=5,6,7,8"), 1)
