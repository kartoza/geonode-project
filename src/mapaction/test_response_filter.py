import importlib

from django.apps import apps
from django.test import TestCase
from geonode.base.models import Thesaurus

from . import services
from .facets import ThesaurusFacetProvider

migration = importlib.import_module("mapaction.migrations.0004_response_filter_title")


class Registry:
    def __init__(self):
        self.providers = []

    def register_facet_provider(self, provider):
        self.providers.append(provider)


class ResponseFilterTitleTests(TestCase):
    def setUp(self):
        Thesaurus.objects.filter(identifier="mapaction-emergency").delete()

    def make(self, identifier, title):
        return Thesaurus.objects.create(identifier=identifier, title=title, facet=True, order=1)

    def title(self, identifier):
        return Thesaurus.objects.get(identifier=identifier).title

    def test_existing_emergency_title_becomes_response(self):
        self.make("mapaction-emergency", "Emergency")
        migration.forward(apps, None)
        self.assertEqual(self.title("mapaction-emergency"), "Response")

        registry = Registry()
        ThesaurusFacetProvider.register(registry, type="select")
        provider = next(p for p in registry.providers if p.name == "mapaction-emergency")
        self.assertEqual(provider.get_info()["label"], "Response")

    def test_custom_title_is_kept(self):
        self.make("mapaction-emergency", "Operation")
        migration.forward(apps, None)
        self.assertEqual(self.title("mapaction-emergency"), "Operation")

    def test_other_thesaurus_titled_emergency_is_kept(self):
        self.make("mapaction-other", "Emergency")
        migration.forward(apps, None)
        self.assertEqual(self.title("mapaction-other"), "Emergency")

    def test_reverse_restores_emergency(self):
        self.make("mapaction-emergency", "Response")
        migration.backward(apps, None)
        self.assertEqual(self.title("mapaction-emergency"), "Emergency")

    def test_fresh_install_is_response(self):
        self.assertFalse(Thesaurus.objects.filter(identifier="mapaction-emergency").exists())
        services.thesaurus("mapaction-emergency")
        self.assertEqual(self.title("mapaction-emergency"), "Response")
