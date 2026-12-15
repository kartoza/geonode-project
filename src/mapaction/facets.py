from distutils.util import strtobool

from django.db.models import Q
from geonode.facets.providers.region import RegionFacetProvider
from geonode.facets.views import GetFacetView, ListFacetsView


def listed_resources(queryset, request):
    """Apply the same advertised rule as the resource list, so facet counts match the results."""
    user = request.user
    try:
        value = request.query_params.get("advertised", "None")
        advertised = strtobool(value) if value.lower() != "all" else "all"
    except Exception:
        advertised = None

    if advertised == "all":
        return queryset
    if advertised is not None:
        return queryset.filter(advertised=advertised)
    if user and user.is_authenticated:
        if user.is_superuser:
            return queryset
        # a single filter keeps the queryset usable by the providers' values().annotate()
        return queryset.filter(Q(advertised=True) | Q(owner=user))
    return queryset.filter(advertised=True)


class ListedFacetsMixin:
    @classmethod
    def _prefilter_topics(cls, request):
        return listed_resources(super()._prefilter_topics(request), request)


class ListedFacetsView(ListedFacetsMixin, ListFacetsView):
    pass


class GetListedFacetView(ListedFacetsMixin, GetFacetView):
    pass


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
