"""Release-audit regressions: login throttling identity and production secrets."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

BACKEND = Path(__file__).resolve().parents[3]


@pytest.fixture
def rates(monkeypatch):
    def _set(**overrides):
        monkeypatch.setattr(
            SimpleRateThrottle,
            "THROTTLE_RATES",
            {"login": "1000/min", "login_user": "1000/min", "password": "1000/min", "import": "1000/min", **overrides},
        )

    cache.clear()
    yield _set
    cache.clear()


def attempt(client, username, forwarded_for=None):
    client.get("/api/v1/auth/csrf/")
    extra = {"HTTP_X_CSRFTOKEN": client.cookies["cah_csrftoken"].value}
    if forwarded_for:
        extra["HTTP_X_FORWARDED_FOR"] = forwarded_for
    return client.post(
        "/api/v1/auth/login/", {"username": username, "password": "wrong"}, format="json", **extra
    ).status_code


@pytest.mark.django_db
def test_behind_proxy_each_client_has_its_own_bucket(users, rates, settings):
    """With nginx in front, REMOTE_ADDR is nginx for everyone. The client identity
    must come from the right-most (proxy-appended) X-Forwarded-For entry."""
    settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "NUM_PROXIES": 1}
    rates(login="3/min")
    client = APIClient(enforce_csrf_checks=True)
    # "6.6.6.6" is forged by the client; nginx appended the real peer address.
    codes = [attempt(client, f"user{i}", "6.6.6.6, 10.0.0.1") for i in range(4)]
    assert codes == [400, 400, 400, 429]
    # A different real client is unaffected even if it forges the same value.
    assert attempt(APIClient(enforce_csrf_checks=True), "someone", "6.6.6.6, 10.0.0.2") == 400


@pytest.mark.django_db
def test_one_account_cannot_be_brute_forced_from_many_addresses(users, rates, settings):
    settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "NUM_PROXIES": 1}
    rates(login_user="2/min")
    codes = [attempt(APIClient(enforce_csrf_checks=True), "eng_staff", f"10.0.1.{i}") for i in range(3)]
    assert codes == [400, 400, 429]
    # usernames are compared case-insensitively
    assert attempt(APIClient(enforce_csrf_checks=True), "ENG_STAFF", "10.0.2.1") == 429
    assert attempt(APIClient(enforce_csrf_checks=True), "eng_manager", "10.0.2.2") == 400


def _import_prod(**env):
    base = {k: v for k, v in os.environ.items() if not k.startswith(("DJANGO_", "POSTGRES_"))}
    base.update({"DJANGO_SETTINGS_MODULE": "config.settings.prod", **env})
    return subprocess.run(
        [sys.executable, "-c", "import django; django.setup()"],
        cwd=BACKEND,
        env=base,
        capture_output=True,
        text=True,
        check=False,
    )


GOOD_KEY = "k" * 20 + "Q9vX2mLr7TzWp4NbYc8H" + "a" * 10
GOOD_DB = "Zt4-random-db-pass-9X"


@pytest.mark.parametrize(
    ("env", "fragment"),
    [
        ({"POSTGRES_PASSWORD": GOOD_DB}, "DJANGO_SECRET_KEY"),
        ({"DJANGO_SECRET_KEY": "short", "POSTGRES_PASSWORD": GOOD_DB}, "DJANGO_SECRET_KEY"),
        (
            {"DJANGO_SECRET_KEY": "replace-with-a-long-random-string-xxxxxxxxxxxxxxx", "POSTGRES_PASSWORD": GOOD_DB},
            "DJANGO_SECRET_KEY",
        ),
        ({"DJANGO_SECRET_KEY": GOOD_KEY, "POSTGRES_PASSWORD": "change-me-local-db-password"}, "POSTGRES_PASSWORD"),
        ({"DJANGO_SECRET_KEY": GOOD_KEY, "POSTGRES_PASSWORD": "ci-only-not-a-secret"}, "POSTGRES_PASSWORD"),
        ({"DJANGO_SECRET_KEY": GOOD_KEY}, "POSTGRES_PASSWORD"),
    ],
)
def test_production_refuses_missing_or_example_secrets(env, fragment):
    result = _import_prod(**env)
    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr and fragment in result.stderr


def test_production_starts_with_strong_secrets():
    result = _import_prod(DJANGO_SECRET_KEY=GOOD_KEY, POSTGRES_PASSWORD=GOOD_DB)
    assert result.returncode == 0, result.stderr
