import datetime as dt

import pytest
from django.utils import timezone

from apps.assets.models import AssetStatus
from apps.loans import services as loans
from apps.loans.models import Loan
from apps.maintenance import services as maintenance
from apps.reservations import services as reservations

pytestmark = pytest.mark.django_db


def test_dashboard_counts_from_real_data(client_for, make_asset, users):
    now = timezone.now()
    a1, a2, a3 = make_asset(), make_asset(), make_asset()
    make_asset(status=AssetStatus.RETIRED)
    make_asset("lib")
    loan = loans.issue_loan(users["eng_staff"], a1, users["eng_borrower"], now + dt.timedelta(hours=10))
    loans.issue_loan(users["eng_staff"], a2, users["eng_borrower2"], now + dt.timedelta(days=5))
    Loan.objects.filter(pk=loan.pk).update(issued_at=now - dt.timedelta(days=2), due_at=now - dt.timedelta(hours=1))
    reservations.request_reservation(
        users["eng_borrower"], a3, now + dt.timedelta(days=1), now + dt.timedelta(days=1, hours=2), "x"
    )
    maintenance.open_ticket(
        users["eng_staff"], a3, title="Broken hinge", priority="critical", takes_asset_out_of_service=False
    )

    data = client_for("eng_staff").get("/api/v1/dashboard/").data
    assert data["scope"] == "departments"
    assert data["assets_total"] == 4
    assert data["assets_by_status"]["retired"] == 1
    assert data["assets_available"] == 1  # a3 only (a1, a2 on loan)
    assert data["loans_active"] == 2 and data["loans_overdue"] == 1
    assert data["reservations_pending"] == 1
    assert data["maintenance_open"] == 1 and data["maintenance_by_priority"] == {"critical": 1}

    admin = client_for("admin").get("/api/v1/dashboard/").data
    assert admin["scope"] == "all" and admin["assets_total"] == 5
    assert len(admin["recent_activity"]) > 0

    lib = client_for("lib_staff").get("/api/v1/dashboard/").data
    assert lib["assets_total"] == 1 and lib["loans_active"] == 0

    borrower = client_for("eng_borrower").get("/api/v1/dashboard/").data
    assert borrower["scope"] == "personal" and borrower["assets_total"] == 0
    assert borrower["my_active_loans"] == 1 and borrower["my_upcoming_reservations"] == 1
    assert borrower["recent_activity"] == []


def test_dashboard_department_filter_cannot_widen_scope(client_for, make_asset, depts):
    make_asset("lib")
    data = client_for("eng_staff").get(f"/api/v1/dashboard/?department={depts['lib'].id}").data
    assert data["assets_total"] == 0
