from datetime import datetime, timezone

from django.test import TestCase

from geonode.base.models import Thesaurus, ThesaurusKeyword
from geonode.documents.models import Document
from geonode.people.models import Profile

from .facets import ThesaurusFacetProvider
from .models import Emergency, MapSeries, MapVersion


def when(year, month=1):
    return datetime(year, month, 1, tzinfo=timezone.utc)


class EmergencyFacetOrderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.thesaurus = Thesaurus.objects.create(identifier="mapaction-emergency", title="Emergency", facet=True, order=1)
        cls.owner = owner = Profile.objects.create(username="owner")
        # label, map dates (None = undated map), documents attached. Counts run opposite to dates.
        spec = [("Old flood", [when(2018), when(2019)], 3), ("New quake", [when(2025, 5), when(2025, 3)], 1),
                ("Mid storm", [when(2022)], 2), ("No date b", [None], 1), ("No date a", [None], 1),
                ("No maps", [], 0)]
        for i, (label, dates, docs) in enumerate(spec):
            kw = ThesaurusKeyword.objects.create(thesaurus=cls.thesaurus, alt_label=label)
            em = Emergency.objects.create(code=f"e{i}", title=label, keyword=kw)
            for n, date in enumerate(dates):
                doc = Document.objects.create(title=f"{label} {n}", owner=owner, uuid=f"{i}-{n}")
                series = MapSeries.objects.create(emergency=em, map_number=f"MA{n}")
                MapVersion.objects.create(series=series, version=1, resource=doc, map_created=date, source="manual")
                doc.tkeywords.add(kw)
            for n in range(len(dates), docs):
                doc = Document.objects.create(title=f"{label} extra {n}", owner=owner, uuid=f"{i}-x{n}")
                doc.tkeywords.add(kw)
        cls.provider = ThesaurusFacetProvider("mapaction-emergency", "Emergency", 1, {})
        cls.all = Document.objects.all()

    def labels(self, **kw):
        return [t["label"] for t in self.provider.get_facet_items(self.all, **kw)[1]]

    def test_newest_start_date_first_then_undated_by_label(self):
        self.assertEqual(self.labels(end=10), ["New quake", "Mid storm", "Old flood", "No date a", "No date b"])

    def test_start_is_earliest_latest_map(self):
        # A superseded 2010 version must not pull Mid storm's start back before Old flood
        series = MapSeries.objects.get(emergency__title="Mid storm")
        old = Document.objects.create(title="superseded", owner=self.owner, uuid="old")
        MapVersion.objects.create(series=series, version=2, resource=old, map_created=when(2010), source="manual",
                                  is_latest=False)
        old.tkeywords.add(ThesaurusKeyword.objects.get(alt_label="Mid storm"))
        self.assertEqual(self.labels(end=10)[:3], ["New quake", "Mid storm", "Old flood"])

    def test_paging_slices_after_sorting(self):
        self.assertEqual(self.labels(start=0, end=2), ["New quake", "Mid storm"])
        self.assertEqual(self.labels(start=2, end=4), ["Old flood", "No date a"])

    def test_total_is_unaffected(self):
        self.assertEqual(self.provider.get_facet_items(self.all, 0, 2)[0], 5)

    def test_register_builds_our_provider_class(self):
        class Registry:
            providers = []

            def register_facet_provider(self, provider):
                self.providers.append(provider)

        ThesaurusFacetProvider.register(Registry(), type="select")
        self.assertEqual([type(p) for p in Registry.providers], [ThesaurusFacetProvider])
        self.assertEqual(Registry.providers[0].name, "mapaction-emergency")
