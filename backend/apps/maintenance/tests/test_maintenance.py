import datetime as dt

import pytest
from django.utils import timezone

from apps.assets.models import AssetStatus
from apps.audit.models import AuditEvent
from apps.loans import services as loans
from apps.maintenance.models import MaintenanceStatusChange

pytestmark = pytest.mark.django_db


def open_ticket(client, asset, **extra):
    return client.post("/api/v1/maintenance/", {"asset": asset.id, "title": "Fan noise", "priority": "high", **extra})


def transition(client, ticket_id, status, **extra):
    return client.post(f"/api/v1/maintenance/{ticket_id}/transition/", {"status": status, **extra})


def test_full_lifecycle_toggles_asset_status(client_for, make_asset, users):
    asset = make_asset()
    staff = client_for("eng_staff")
    created = open_ticket(staff, asset, assignee=users["eng_staff2"].id)
    assert created.status_code == 201, created.data
    tid = created.data["id"]
    asset.refresh_from_db()
    assert asset.status == AssetStatus.IN_MAINTENANCE
    assert staff.get(f"/api/v1/assets/{asset.id}/").data["is_available"] is False

    assert transition(staff, tid, "in_progress", note="Opened chassis").status_code == 200
    assert transition(staff, tid, "on_hold", note="Waiting for part").status_code == 200
    assert transition(staff, tid, "resolved").status_code == 409  # resolution notes required
    done = transition(staff, tid, "resolved", resolution_notes="Replaced fan", cost="45.50")
    assert done.status_code == 200 and done.data["cost"] == "45.50"
    assert [h["to_status"] for h in done.data["history"]] == ["open", "in_progress", "on_hold", "resolved"]
    asset.refresh_from_db()
    assert asset.status == AssetStatus.IN_SERVICE
    assert transition(staff, tid, "in_progress").status_code == 409  # terminal
    assert AuditEvent.objects.filter(action="maintenance.status_changed").count() == 3


def test_asset_stays_in_maintenance_while_another_ticket_open(client_for, make_asset):
    asset = make_asset()
    staff = client_for("eng_staff")
    first = open_ticket(staff, asset).data["id"]
    second = open_ticket(staff, asset).data["id"]
    transition(staff, first, "cancelled")
    asset.refresh_from_db()
    assert asset.status == AssetStatus.IN_MAINTENANCE
    transition(staff, second, "cancelled")
    asset.refresh_from_db()
    assert asset.status == AssetStatus.IN_SERVICE


def test_non_blocking_ticket_keeps_asset_available(client_for, make_asset):
    asset = make_asset()
    open_ticket(client_for("eng_staff"), asset, takes_asset_out_of_service=False)
    asset.refresh_from_db()
    assert asset.status == AssetStatus.IN_SERVICE


def test_borrower_can_report_but_not_take_offline_or_manage(client_for, make_asset, users):
    asset = make_asset()
    created = open_ticket(
        client_for("eng_borrower"), asset, takes_asset_out_of_service=True, assignee=users["eng_staff"].id
    )
    assert created.status_code == 201
    assert created.data["takes_asset_out_of_service"] is False and created.data["assignee"] is None
    asset.refresh_from_db()
    assert asset.status == AssetStatus.IN_SERVICE
    tid = created.data["id"]
    assert transition(client_for("eng_borrower"), tid, "cancelled").status_code == 403
    assert client_for("eng_borrower").patch(f"/api/v1/maintenance/{tid}/", {"priority": "low"}).status_code == 403
    assert client_for("eng_borrower").get("/api/v1/maintenance/").data["count"] == 1
    assert client_for("eng_borrower2").get("/api/v1/maintenance/").data["count"] == 0


def test_cannot_take_loaned_asset_offline(client_for, make_asset, users):
    asset = make_asset()
    loans.issue_loan(users["eng_staff"], asset, users["eng_borrower"], timezone.now() + dt.timedelta(days=1))
    response = open_ticket(client_for("eng_staff"), asset)
    assert response.status_code == 409


def test_assignee_must_be_department_staff(client_for, make_asset, users):
    asset = make_asset()
    assert open_ticket(client_for("eng_staff"), asset, assignee=users["lib_staff"].id).status_code == 409
    assert open_ticket(client_for("eng_staff"), asset, assignee=users["eng_borrower"].id).status_code == 409


def test_other_department_cannot_see_or_act(client_for, make_asset):
    tid = open_ticket(client_for("eng_staff"), make_asset()).data["id"]
    assert client_for("lib_manager").get(f"/api/v1/maintenance/{tid}/").status_code == 404
    assert transition(client_for("lib_manager"), tid, "cancelled").status_code == 404
    assert open_ticket(client_for("lib_staff"), make_asset("eng")).status_code == 400


def test_update_ticket_and_negative_cost(client_for, make_asset):
    staff = client_for("eng_staff")
    tid = open_ticket(staff, make_asset()).data["id"]
    assert staff.patch(f"/api/v1/maintenance/{tid}/", {"priority": "critical"}).data["priority"] == "critical"
    assert staff.patch(f"/api/v1/maintenance/{tid}/", {"cost": "-5"}).status_code == 400
    assert staff.patch(f"/api/v1/maintenance/{tid}/", {"status": "resolved"}).data["status"] == "open"
    assert MaintenanceStatusChange.objects.filter(ticket_id=tid).count() == 1


def test_retired_asset_rejects_tickets(client_for, make_asset):
    assert open_ticket(client_for("eng_staff"), make_asset(status=AssetStatus.RETIRED)).status_code == 409


def test_retire_blocked_by_open_ticket(client_for, make_asset):
    asset = make_asset()
    open_ticket(client_for("eng_staff"), asset)
    response = client_for("eng_manager").post(
        f"/api/v1/assets/{asset.id}/lifecycle/", {"status": "retired", "reason": "x"}
    )
    assert response.status_code == 409
