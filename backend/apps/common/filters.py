"""Filtering that never acts as an existence oracle.

django-filter turns foreign-key filters into ModelChoiceFilters, which answer
"400 Select a valid choice" for ids that don't exist and "200 []" for ids that
exist in another department. Plain number filters answer "200 []" for both.
"""

import django_filters
from django.db import models
from django_filters.rest_framework import DjangoFilterBackend

_FK_AS_NUMBER = {"filter_class": django_filters.NumberFilter}


class FilterSet(django_filters.FilterSet):
    FILTER_DEFAULTS = {
        **django_filters.FilterSet.FILTER_DEFAULTS,
        models.ForeignKey: _FK_AS_NUMBER,
        models.OneToOneField: _FK_AS_NUMBER,
    }


class FilterBackend(DjangoFilterBackend):
    filterset_base = FilterSet
