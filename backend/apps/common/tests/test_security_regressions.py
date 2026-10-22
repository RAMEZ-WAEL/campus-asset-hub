"""Regression tests for findings from the independent security review (docs/SECURITY.md)."""

import datetime as dt

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit import service as audit
from apps.loans import services as loans
from apps.maintenance import services as maintenance
from apps.organization.models import Membership
from apps.reservations import services as reservations

pytestmark = pytest.mark.django_db


def test_forged_forwarded_for_cannot_reset_login_throttle(users, settings):
    from rest_framework.throttling import ScopedRateThrottle

    cache.clear()
    original = ScopedRateThrottle.THROTTLE_RATES
    ScopedRateThrottle.THROTTLE_RATES = {"login": "3/min", "import": "9/min"}
    try:
        client = APIClient(enforce_csrf_checks=True)
        client.get("/api/v1/auth/csrf/")
        token = client.cookies["cah_csrftoken"].value
        codes = [
            client.post(
                "/api/v1/auth/login/",
                {"username": "eng_staff", "password": "guess"},
                format="json",
                HTTP_X_CSRFTOKEN=token,
                HTTP_X_FORWARDED_FOR=f"10.0.0.{i}",
            ).status_code
            for i in range(5)
        ]
        assert codes[3:] == [429, 429]
    finally:
        ScopedRateThrottle.THROTTLE_RATES = original
        cache.clear()


def test_borrower_cannot_probe_hidden_serials_or_custodians(client_for, make_asset, users):
    make_asset("eng", serial_number="SECRET-SN-123", custodian=users["eng_staff"])
    borrower = client_for("eng_borrower")
    assert borrower.get("/api/v1/assets/?search=SECRET-SN").data["count"] == 0
    assert borrower.get(f"/api/v1/assets/?custodian={users['eng_staff'].id}").data["count"] == 0
    assert borrower.get("/api/v1/assets/?warranty_expires_before=2999-01-01").data["count"] == 0
    staff = client_for("eng_staff")
    assert staff.get("/api/v1/assets/?search=SECRET-SN").data["count"] == 1
    assert staff.get(f"/api/v1/assets/?custodian={users['eng_staff'].id}").data["count"] == 1


def test_reporter_does_not_see_internal_ticket_data(client_for, make_asset, users):
    asset = make_asset("eng")
    ticket = maintenance.open_ticket(users["eng_borrower"], asset, title="Sticky key")
    maintenance.transition(
        users["eng_staff"],
        ticket,
        "resolved",
        note="internal: blamed borrower",
        resolution_notes="Keyboard swap",
        cost=80,
    )
    data = client_for("eng_borrower").get(f"/api/v1/maintenance/{ticket.id}/").data
    assert data["status"] == "resolved"
    assert data["cost"] is None and data["resolution_notes"] == ""
    assert all(h["note"] == "" for h in data["history"])
    staff = client_for("eng_staff").get(f"/api/v1/maintenance/{ticket.id}/").data
    assert staff["cost"] == "80.00"


def test_directory_department_filter_cannot_reveal_other_departments(client_for, depts, users):
    Membership.objects.create(user=users["eng_borrower"], department=depts["lib"], role="manager")
    response = client_for("eng_staff").get(f"/api/v1/directory/?department={depts['lib'].id}")
    assert response.data["count"] == 0
    # role filter no longer exists
    names = {
        u["username"]
        for u in client_for("eng_staff").get("/api/v1/directory/?memberships__role=manager").data["results"]
    }
    assert "eng_borrower" in names and "lib_manager" not in names


def test_asset_history_hides_previous_department_events(client_for, make_asset, users, depts):
    asset = make_asset("eng")
    start = timezone.now() + dt.timedelta(days=1)
    reservations.request_reservation(users["eng_borrower"], asset, start, start + dt.timedelta(hours=1), "eng secret")
    Membership.objects.create(user=users["eng_manager"], department=depts["lib"], role="manager")
    client_for("eng_manager").patch(f"/api/v1/assets/{asset.id}/", {"department": depts["lib"].id})
    events = client_for("lib_staff").get(f"/api/v1/assets/{asset.id}/history/").data["results"]
    assert events and all(e["department_id"] == depts["lib"].id for e in events)
    assert not any("eng secret" in str(e["metadata"]) for e in events)


def test_fk_filters_are_not_existence_oracles(client_for, make_asset):
    foreign = make_asset("lib")
    client = client_for("eng_borrower")
    for url in (
        f"/api/v1/reservations/?asset={foreign.id}",
        "/api/v1/reservations/?asset=999999",
        "/api/v1/loans/?asset=999999",
        "/api/v1/maintenance/?asset=999999",
        "/api/v1/assets/?category=999999",
    ):
        response = client.get(url)
        assert response.status_code == 200 and response.data["count"] == 0, url


def test_loan_reservation_field_gives_one_message(client_for, make_asset, users):
    asset = make_asset("eng")
    start = timezone.now() + dt.timedelta(minutes=5)
    lib_res = reservations.request_reservation(
        users["lib_borrower"], make_asset("lib"), start, start + dt.timedelta(hours=1), "x"
    )
    base = {
        "asset": asset.id,
        "borrower": users["eng_borrower"].id,
        "due_at": (start + dt.timedelta(hours=3)).isoformat(),
    }
    unknown = client_for("eng_staff").post("/api/v1/loans/", {**base, "reservation": 999999})
    foreign = client_for("eng_staff").post("/api/v1/loans/", {**base, "reservation": lib_res.id})
    assert unknown.data["errors"]["reservation"] == foreign.data["errors"]["reservation"]


def test_staff_cannot_issue_loans_to_themselves(client_for, make_asset, users):
    response = client_for("eng_staff").post(
        "/api/v1/loans/",
        {
            "asset": make_asset("eng").id,
            "borrower": users["eng_staff"].id,
            "due_at": (timezone.now() + dt.timedelta(days=1)).isoformat(),
        },
    )
    assert response.status_code == 409 and response.data["code"] == "self_issue"
    # a colleague can
    loan = loans.issue_loan(
        users["eng_staff2"], make_asset("eng"), users["eng_staff"], timezone.now() + dt.timedelta(days=1)
    )
    assert loan.borrower == users["eng_staff"]


def test_audit_record_strips_sensitive_metadata(users):
    event = audit.record(
        actor=users["admin"], action="x.y", entity_type="t", entity_id=1, metadata={"Password": "p", "ok": 1}
    )
    assert event.metadata == {"ok": 1}


def test_transaction_conflicts_become_409_not_500():
    from django.db import OperationalError

    from apps.common.exceptions import api_exception_handler

    class DriverError(Exception):
        def __init__(self, sqlstate):
            super().__init__(sqlstate)
            self.sqlstate = sqlstate

    deadlock = OperationalError("deadlock detected")
    deadlock.__cause__ = DriverError("40P01")
    response = api_exception_handler(deadlock, {})
    assert response.status_code == 409 and response.data["code"] == "retry"
    outage = OperationalError("connection lost")
    outage.__cause__ = DriverError("08006")
    assert api_exception_handler(outage, {}) is None  # genuine outages still raise
