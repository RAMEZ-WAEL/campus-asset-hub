import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditEvent
from conftest import PASSWORD

pytestmark = pytest.mark.django_db


def csrf_client() -> tuple[APIClient, str]:
    client = APIClient(enforce_csrf_checks=True)
    client.get("/api/v1/auth/csrf/")
    return client, client.cookies["cah_csrftoken"].value


def test_login_requires_csrf_token(users):
    client = APIClient(enforce_csrf_checks=True)
    response = client.post("/api/v1/auth/login/", {"username": "eng_staff", "password": PASSWORD}, format="json")
    assert response.status_code == 403


def test_login_session_me_and_logout(users):
    client, token = csrf_client()
    response = client.post(
        "/api/v1/auth/login/", {"username": "eng_staff", "password": PASSWORD}, format="json", HTTP_X_CSRFTOKEN=token
    )
    assert response.status_code == 200
    assert response.data["username"] == "eng_staff"
    assert response.data["memberships"][0]["role"] == "staff"
    assert "cah_session" in client.cookies
    assert client.cookies["cah_session"]["httponly"]
    assert AuditEvent.objects.filter(action="auth.login", actor=users["eng_staff"]).exists()

    me = client.get("/api/v1/auth/me/")
    assert me.status_code == 200 and me.data["is_system_admin"] is False

    token = client.cookies["cah_csrftoken"].value  # rotated on login
    # unsafe request without CSRF header is refused even when logged in
    assert client.post("/api/v1/auth/logout/").status_code == 403
    assert client.post("/api/v1/auth/logout/", HTTP_X_CSRFTOKEN=token).status_code == 204
    assert client.get("/api/v1/auth/me/").status_code == 401


def test_wrong_password_is_generic_and_audited(users):
    client, token = csrf_client()
    for username in ("eng_staff", "nobody"):
        response = client.post(
            "/api/v1/auth/login/",
            {"username": username, "password": "wrong-password"},
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )
        assert response.status_code == 400
        assert response.data["detail"] == "Invalid username or password."
    event = AuditEvent.objects.filter(action="auth.login_failed").first()
    assert event.metadata == {"username": "nobody"}
    assert "password" not in str(AuditEvent.objects.values_list("metadata", flat=True))


def test_inactive_user_cannot_log_in(users):
    users["eng_staff"].is_active = False
    users["eng_staff"].save()
    client, token = csrf_client()
    response = client.post(
        "/api/v1/auth/login/", {"username": "eng_staff", "password": PASSWORD}, format="json", HTTP_X_CSRFTOKEN=token
    )
    assert response.status_code == 400


def test_login_is_rate_limited(users, settings):
    from django.core.cache import cache

    cache.clear()
    settings.REST_FRAMEWORK = {
        **settings.REST_FRAMEWORK,
        "DEFAULT_THROTTLE_RATES": {"login": "3/min", "import": "9/min"},
    }
    from rest_framework.throttling import ScopedRateThrottle

    ScopedRateThrottle.THROTTLE_RATES = settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
    try:
        client, token = csrf_client()
        codes = [
            client.post(
                "/api/v1/auth/login/", {"username": "x", "password": "y"}, format="json", HTTP_X_CSRFTOKEN=token
            ).status_code
            for _ in range(5)
        ]
        assert codes[:3] == [400, 400, 400]
        assert codes[3] == 429
    finally:
        from django.conf import settings as live

        ScopedRateThrottle.THROTTLE_RATES = live.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
        cache.clear()


def test_anonymous_requests_are_rejected(db):
    for url in ("/api/v1/assets/", "/api/v1/loans/", "/api/v1/audit-events/", "/api/v1/dashboard/"):
        assert APIClient().get(url).status_code == 401


def test_schema_requires_authentication(client_for):
    assert APIClient().get("/api/v1/schema/").status_code == 401
    assert client_for("eng_borrower").get("/api/v1/schema/").status_code == 200


def test_health_is_public(db):
    assert APIClient().get("/api/v1/health/").json() == {"status": "ok"}


def test_password_change(client_for, users):
    client = client_for("eng_borrower")
    bad = client.post("/api/v1/auth/password/", {"current_password": "nope", "new_password": "Another-Strong-77"})
    assert bad.status_code == 400
    weak = client.post("/api/v1/auth/password/", {"current_password": PASSWORD, "new_password": "123"})
    assert weak.status_code == 400
    ok = client.post("/api/v1/auth/password/", {"current_password": PASSWORD, "new_password": "Another-Strong-77"})
    assert ok.status_code == 204
    users["eng_borrower"].refresh_from_db()
    assert users["eng_borrower"].check_password("Another-Strong-77")
