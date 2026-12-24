"""Filtering that never acts as an existence oracle.

django-filter turns foreign-key filters into ModelChoiceFilters, which answer
"400 Select a valid choice" for ids that don't exist and "200 []" for ids that
exist in another department. Plain number filters answer "200 []" for both.
"""

import django_filters
from django.core.exceptions import FieldDoesNotExist
from django.db import models
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import OrderingFilter

_FK_AS_NUMBER = {"filter_class": django_filters.NumberFilter}


class FilterSet(django_filters.FilterSet):
    FILTER_DEFAULTS = {
        **django_filters.FilterSet.FILTER_DEFAULTS,
        models.ForeignKey: _FK_AS_NUMBER,
        models.OneToOneField: _FK_AS_NUMBER,
    }


class FilterBackend(DjangoFilterBackend):
    filterset_base = FilterSet


class StableOrderingFilter(OrderingFilter):
    """``?ordering=`` with a tie-breaker, and empty values last in both directions.

    Rows that sort equal have no fixed order in PostgreSQL, so without the id at
    the end two pages of the same list can repeat a row and skip another one.
    """

    def filter_queryset(self, request, queryset, view):
        ordering = list(self.get_ordering(request, queryset, view) or ())
        if not ordering:
            return queryset
        if not any(term.lstrip("-") in ("id", "pk") for term in ordering):
            ordering.append("-id" if ordering[-1].startswith("-") else "id")
        return queryset.order_by(*(self.term(queryset.model, term) for term in ordering))

    def term(self, model, term: str):
        name = term.lstrip("-")
        try:
            nullable = model._meta.get_field(name).null
        except FieldDoesNotExist:  # an annotation or a related field
            nullable = False
        # Only where needed: NULLS LAST on a column without nulls would stop PostgreSQL using its index.
        return models.F(name).desc(nulls_last=True) if nullable and term.startswith("-") else term
