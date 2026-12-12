from django.db.models import Min

from geonode.facets.models import DEFAULT_FACET_PAGE_SIZE
from geonode.facets.providers.region import RegionFacetProvider
from geonode.facets.providers.thesaurus import ThesaurusFacetProvider as GeoNodeThesaurusFacetProvider

from .models import MapVersion

EMERGENCY_THESAURUS = "mapaction-emergency"


def emergency_start_dates(keyword_ids):
    """Earliest map date per Emergency filter term: the start date the Emergencies page uses."""
    rows = (MapVersion.objects.filter(is_latest=True, map_created__isnull=False,
                                      series__emergency__keyword_id__in=keyword_ids)
            .values("series__emergency__keyword_id").annotate(start=Min("map_created")))
    return {r["series__emergency__keyword_id"]: r["start"] for r in rows}


class ThesaurusFacetProvider(GeoNodeThesaurusFacetProvider):
    """GeoNode's thesaurus filters, with the Emergency list newest first."""

    def get_facet_items(self, queryset, start=0, end=DEFAULT_FACET_PAGE_SIZE, **kwargs):
        if self.name != EMERGENCY_THESAURUS:
            return super().get_facet_items(queryset, start, end, **kwargs)
        # GeoNode orders by count and slices in the query, so sort the whole list before taking the page
        cnt, topics = super().get_facet_items(queryset, 0, None, **kwargs)
        starts = emergency_start_dates(t["key"] for t in topics)

        def newest_first(topic):
            date = starts.get(topic["key"])
            return (date is None, -date.timestamp() if date else 0, topic["label"].lower())

        topics.sort(key=newest_first)
        return cnt, topics[start:end]

    @classmethod
    def register(cls, registry, **kwargs) -> None:
        # GeoNode's register() instantiates its own class; hand it a registry that swaps in ours
        class _Registry:
            @staticmethod
            def register_facet_provider(provider):
                provider.__class__ = cls
                registry.register_facet_provider(provider)

        super().register(_Registry, **kwargs)


class CountryFacetProvider(RegionFacetProvider):
    """GeoNode's Region filter, labelled the way MapAction talks about it."""

    def get_info(self, lang="en", **kwargs):
        info = super().get_info(lang=lang, **kwargs)
        info["label"] = "Country"
        return info

    @classmethod
    def register(cls, registry, **kwargs) -> None:
        # GeoNode's RegionFacetProvider.register() instantiates its own class; register ours instead
        registry.register_facet_provider(cls(**kwargs))
