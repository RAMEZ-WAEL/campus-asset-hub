"""Shared fixtures: two departments, users with every role, and API clients."""

import datetime as dt

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from apps.accounts.models import User
from apps.assets.models import Asset, Category
from apps.organization.models import Department, Membership, MembershipRole

PASSWORD = "Correct-Horse-42!"


def make_user(username: str, *, admin: bool = False, **memberships) -> User:
    user = User.objects.create_user(
        username=username, email=f"{username}@uni.test", password=PASSWORD, is_system_admin=admin
    )
    for dept, role in memberships.items():
        Membership.objects.create(user=user, department=Department.objects.get(code=dept), role=role)
    return user


@pytest.fixture
def depts(db):
    return {
        "eng": Department.objects.create(code="eng", name="Engineering"),
        "lib": Department.objects.create(code="lib", name="Library"),
    }


@pytest.fixture
def users(depts):
    return {
        "admin": make_user("admin", admin=True),
        "eng_manager": make_user("eng_manager", eng=MembershipRole.MANAGER),
        "eng_staff": make_user("eng_staff", eng=MembershipRole.STAFF),
        "eng_staff2": make_user("eng_staff2", eng=MembershipRole.STAFF),
        "eng_borrower": make_user("eng_borrower", eng=MembershipRole.BORROWER),
        "eng_borrower2": make_user("eng_borrower2", eng=MembershipRole.BORROWER),
        "lib_manager": make_user("lib_manager", lib=MembershipRole.MANAGER),
        "lib_staff": make_user("lib_staff", lib=MembershipRole.STAFF),
        "lib_borrower": make_user("lib_borrower", lib=MembershipRole.BORROWER),
        "outsider": make_user("outsider"),
    }


@pytest.fixture
def category(db):
    return Category.objects.create(name="Laptop")


@pytest.fixture
def make_asset(depts, category):
    counter = {"n": 0}

    def _make(dept: str = "eng", **kwargs) -> Asset:
        counter["n"] += 1
        defaults = {
            "inventory_tag": f"{dept.upper()}-{counter['n']:04d}",
            "name": f"Test laptop {counter['n']}",
            "category": category,
            "department": depts[dept],
            "serial_number": f"SN-{dept}-{counter['n']}",
        }
        defaults.update(kwargs)
        return Asset.objects.create(**defaults)

    return _make


@pytest.fixture
def client_for(users):
    def _client(name: str) -> APIClient:
        client = APIClient()
        client.force_authenticate(users[name])
        return client

    return _client


@pytest.fixture
def now():
    return timezone.now()


@pytest.fixture
def rates(monkeypatch):
    """Set throttle rates for one test; everything is restored afterwards."""

    def _set(**overrides):
        monkeypatch.setattr(
            SimpleRateThrottle,
            "THROTTLE_RATES",
            {"login": "1000/min", "login_user": "1000/min", "password": "1000/min", "import": "1000/min", **overrides},
        )

    cache.clear()
    yield _set
    cache.clear()


def at(hours: float, base: dt.datetime | None = None) -> str:
    """ISO timestamp ``hours`` from now (or from base), rounded to the minute."""
    value = (base or timezone.now()).replace(second=0, microsecond=0) + dt.timedelta(hours=hours)
    return value.isoformat()
