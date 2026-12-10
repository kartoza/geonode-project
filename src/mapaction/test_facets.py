from types import SimpleNamespace
from unittest.mock import MagicMock

from django.db.models import Q
from django.test import SimpleTestCase
from django.urls import resolve

from mapaction.facets import GetListedFacetView, ListedFacetsView, listed_resources


def make_request(user, **params):
    return SimpleNamespace(user=user, query_params=params)


ANONYMOUS = SimpleNamespace(is_authenticated=False, is_anonymous=True, is_superuser=False)
MEMBER = SimpleNamespace(is_authenticated=True, is_anonymous=False, is_superuser=False)
ADMIN = SimpleNamespace(is_authenticated=True, is_anonymous=False, is_superuser=True)


class ListedResourcesTests(SimpleTestCase):
    def test_anonymous_sees_only_advertised(self):
        qs = MagicMock()
        result = listed_resources(qs, make_request(ANONYMOUS))
        qs.filter.assert_called_once_with(advertised=True)
        self.assertIs(result, qs.filter.return_value)

    def test_member_sees_advertised_or_own(self):
        qs = MagicMock()
        result = listed_resources(qs, make_request(MEMBER))
        qs.filter.assert_called_once_with(Q(advertised=True) | Q(owner=MEMBER))
        self.assertIs(result, qs.filter.return_value)

    def test_superuser_sees_everything(self):
        qs = MagicMock()
        self.assertIs(listed_resources(qs, make_request(ADMIN)), qs)
        qs.filter.assert_not_called()

    def test_advertised_all_disables_the_filter(self):
        qs = MagicMock()
        self.assertIs(listed_resources(qs, make_request(ANONYMOUS, advertised="all")), qs)
        qs.filter.assert_not_called()

    def test_advertised_false_filters_on_false(self):
        qs = MagicMock()
        listed_resources(qs, make_request(ADMIN, advertised="false"))
        qs.filter.assert_called_once_with(advertised=False)

    def test_advertised_true_filters_on_true(self):
        qs = MagicMock()
        listed_resources(qs, make_request(ANONYMOUS, advertised="true"))
        qs.filter.assert_called_once_with(advertised=True)

    def test_garbage_value_falls_back_to_default(self):
        qs = MagicMock()
        listed_resources(qs, make_request(ANONYMOUS, advertised="maybe"))
        qs.filter.assert_called_once_with(advertised=True)


class FacetRoutesTests(SimpleTestCase):
    def test_get_facet_resolves_to_listed_view(self):
        self.assertIs(resolve("/api/v2/facets/language").func.view_class, GetListedFacetView)

    def test_list_facets_resolves_to_listed_view(self):
        self.assertIs(resolve("/api/v2/facets").func.view_class, ListedFacetsView)
