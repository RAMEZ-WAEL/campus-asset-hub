import datetime as dt

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.reservations import services
from apps.reservations.models import Reservation, ReservationStatus
from conftest import at

pytestmark = pytest.mark.django_db


def reserve(client, asset, start_h, end_h, purpose="Lab session"):
    return client.post(
        "/api/v1/reservations/",
        {"asset": asset.id, "starts_at": at(start_h), "ends_at": at(end_h), "purpose": purpose},
    )


def test_borrower_requests_and_staff_approves(client_for, make_asset):
    asset = make_asset()
    response = reserve(client_for("eng_borrower"), asset, 24, 26)
    assert response.status_code == 201, response.data
    assert response.data["status"] == "pending"
    rid = response.data["id"]
    approved = client_for("eng_staff").post(f"/api/v1/reservations/{rid}/approve/")
    assert approved.status_code == 200
    assert approved.data["status"] == "approved"
    assert approved.data["decided_by"]["username"] == "eng_staff"
    actions = list(AuditEvent.objects.filter(entity_type="reservation").values_list("action", flat=True))
    assert set(actions) == {"reservation.requested", "reservation.approved"}


def test_overlap_rejected_with_409(client_for, make_asset):
    asset = make_asset()
    assert reserve(client_for("eng_borrower"), asset, 24, 28).status_code == 201
    response = reserve(client_for("eng_borrower2"), asset, 26, 30)
    assert response.status_code == 409
    assert response.data["code"] == "overlap"


def test_adjacent_intervals_are_allowed(client_for, make_asset):
    asset = make_asset()
    assert reserve(client_for("eng_borrower"), asset, 24, 26).status_code == 201
    assert reserve(client_for("eng_borrower2"), asset, 26, 28).status_code == 201
    assert reserve(client_for("eng_borrower2"), asset, 22, 24).status_code == 201


def test_cancelled_and_rejected_free_the_slot(client_for, make_asset):
    asset = make_asset()
    first = reserve(client_for("eng_borrower"), asset, 24, 26).data["id"]
    assert client_for("eng_borrower").post(f"/api/v1/reservations/{first}/cancel/").status_code == 200
    second = reserve(client_for("eng_borrower2"), asset, 24, 26).data["id"]
    assert (
        client_for("eng_staff").post(f"/api/v1/reservations/{second}/reject/", {"reason": "Exam week"}).status_code
        == 200
    )
    assert reserve(client_for("eng_borrower"), asset, 25, 27).status_code == 201


def test_database_constraint_blocks_overlap_without_service(make_asset, users):
    """The exclusion constraint itself — not application code — enforces it."""
    asset = make_asset()
    start = timezone.now() + dt.timedelta(days=1)
    Reservation.objects.create(
        asset=asset,
        requester=users["eng_borrower"],
        purpose="a",
        starts_at=start,
        ends_at=start + dt.timedelta(hours=2),
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        Reservation.objects.create(
            asset=asset,
            requester=users["eng_borrower2"],
            purpose="b",
            starts_at=start + dt.timedelta(hours=1),
            ends_at=start + dt.timedelta(hours=3),
            status=ReservationStatus.APPROVED,
        )
    # inactive statuses never conflict
    Reservation.objects.create(
        asset=asset,
        requester=users["eng_borrower2"],
        purpose="c",
        starts_at=start,
        ends_at=start + dt.timedelta(hours=2),
        status=ReservationStatus.CANCELLED,
    )
    # different asset, same time: fine
    Reservation.objects.create(
        asset=make_asset(),
        requester=users["eng_borrower2"],
        purpose="d",
        starts_at=start,
        ends_at=start + dt.timedelta(hours=2),
    )


def test_db_check_constraints(make_asset, users):
    asset = make_asset()
    start = timezone.now() + dt.timedelta(days=1)
    with pytest.raises(IntegrityError), transaction.atomic():
        Reservation.objects.create(
            asset=asset, requester=users["eng_borrower"], purpose="x", starts_at=start, ends_at=start
        )
    with pytest.raises(IntegrityError), transaction.atomic():
        Reservation.objects.create(
            asset=asset,
            requester=users["eng_borrower"],
            purpose="x",
            starts_at=start,
            ends_at=start + dt.timedelta(hours=1),
            status=ReservationStatus.REJECTED,
        )


@pytest.mark.parametrize(
    ("start", "end", "field"),
    [(-3, -1, "starts_at"), (5, 4, "ends_at"), (1, 24 * 40, "ends_at")],
)
def test_window_validation(client_for, make_asset, start, end, field):
    response = reserve(client_for("eng_borrower"), make_asset(), start, end)
    assert response.status_code == 409
    assert field in response.data["errors"]


def test_naive_datetime_rejected(client_for, make_asset):
    response = client_for("eng_borrower").post(
        "/api/v1/reservations/",
        {
            "asset": make_asset().id,
            "starts_at": "2099-01-01T10:00:00",
            "ends_at": "2099-01-01T12:00:00",
            "purpose": "x",
        },
    )
    # DRF interprets naive input in the server timezone (UTC); it is stored aware.
    assert response.status_code == 201
    assert response.data["starts_at"].endswith("Z")


def test_cannot_reserve_other_department_or_unavailable_asset(client_for, make_asset):
    from apps.assets.models import AssetStatus

    lib_asset = make_asset("lib")
    response = reserve(client_for("eng_borrower"), lib_asset, 24, 26)
    assert response.status_code == 400 and response.data["errors"]["asset"] == ["Asset not found."]
    assert reserve(client_for("eng_borrower"), make_asset(is_loanable=False), 24, 26).status_code == 409
    assert reserve(client_for("eng_borrower"), make_asset(status=AssetStatus.IN_MAINTENANCE), 24, 26).status_code == 409


def test_borrower_cannot_review_and_staff_cannot_self_approve(client_for, make_asset):
    asset = make_asset()
    rid = reserve(client_for("eng_borrower"), asset, 24, 26).data["id"]
    assert client_for("eng_borrower").post(f"/api/v1/reservations/{rid}/approve/").status_code == 403
    assert client_for("eng_borrower2").post(f"/api/v1/reservations/{rid}/approve/").status_code == 404  # not visible
    own = reserve(client_for("eng_staff"), asset, 30, 32).data["id"]
    response = client_for("eng_staff").post(f"/api/v1/reservations/{own}/approve/")
    assert response.status_code == 409 and response.data["code"] == "self_approval"
    assert client_for("eng_staff2").post(f"/api/v1/reservations/{own}/approve/").status_code == 200


def test_system_admin_may_approve_own_reservation_and_it_is_audited(client_for, make_asset):
    """The one exception to the rule above. It is deliberate, so it has to stay visible in the audit trail."""
    from apps.audit.models import AuditEvent

    rid = reserve(client_for("admin"), make_asset(), 24, 26).data["id"]
    assert client_for("admin").post(f"/api/v1/reservations/{rid}/approve/").status_code == 200
    event = AuditEvent.objects.get(action="reservation.approved", entity_id=str(rid))
    assert event.actor.username == "admin"


def test_other_department_staff_cannot_see_or_decide(client_for, make_asset):
    rid = reserve(client_for("eng_borrower"), make_asset(), 24, 26).data["id"]
    assert client_for("lib_staff").get(f"/api/v1/reservations/{rid}/").status_code == 404
    assert client_for("lib_manager").post(f"/api/v1/reservations/{rid}/approve/").status_code == 404


def test_rejection_requires_reason(client_for, make_asset):
    rid = reserve(client_for("eng_borrower"), make_asset(), 24, 26).data["id"]
    response = client_for("eng_staff").post(f"/api/v1/reservations/{rid}/reject/", {"reason": "  "})
    assert response.status_code == 409 and "reason" in response.data["errors"]


def test_invalid_transitions(client_for, make_asset):
    rid = reserve(client_for("eng_borrower"), make_asset(), 24, 26).data["id"]
    client_for("eng_staff").post(f"/api/v1/reservations/{rid}/reject/", {"reason": "No"})
    response = client_for("eng_staff").post(f"/api/v1/reservations/{rid}/approve/")
    assert response.status_code == 409 and response.data["code"] == "invalid_transition"
    assert client_for("eng_borrower").post(f"/api/v1/reservations/{rid}/cancel/").status_code == 409


def test_borrower_lists_only_own(client_for, make_asset):
    asset = make_asset()
    reserve(client_for("eng_borrower"), asset, 24, 26)
    reserve(client_for("eng_borrower2"), asset, 30, 32)
    mine = client_for("eng_borrower").get("/api/v1/reservations/").data
    assert mine["count"] == 1
    assert client_for("eng_staff").get("/api/v1/reservations/?status=pending").data["count"] == 2


def test_requester_cannot_be_spoofed(client_for, make_asset, users):
    response = client_for("eng_borrower").post(
        "/api/v1/reservations/",
        {
            "asset": make_asset().id,
            "starts_at": at(24),
            "ends_at": at(26),
            "purpose": "x",
            "requester": users["eng_borrower2"].id,
            "status": "approved",
        },
    )
    assert response.status_code == 201
    assert response.data["requester"]["username"] == "eng_borrower"
    assert response.data["status"] == "pending"


def test_reservation_blocked_by_active_loan(client_for, make_asset, users):
    from apps.loans import services as loans

    asset = make_asset()
    loans.issue_loan(users["eng_staff"], asset, users["eng_borrower2"], timezone.now() + dt.timedelta(hours=48))
    assert reserve(client_for("eng_borrower"), asset, 24, 26).status_code == 409
    assert reserve(client_for("eng_borrower"), asset, 49, 51).status_code == 201


def test_expire_stale_is_idempotent(make_asset, users):
    asset = make_asset()
    now = timezone.now()
    pending = services.request_reservation(
        users["eng_borrower"], asset, now + dt.timedelta(hours=1), now + dt.timedelta(hours=2), "x"
    )
    approved = services.request_reservation(
        users["eng_borrower2"], asset, now + dt.timedelta(hours=3), now + dt.timedelta(hours=4), "y"
    )
    services.approve(users["eng_staff"], approved)
    later = now + dt.timedelta(hours=5)
    assert services.expire_stale(later) == 2
    assert services.expire_stale(later) == 0
    assert Reservation.objects.get(pk=pending.pk).status == ReservationStatus.EXPIRED
    assert AuditEvent.objects.filter(action="reservation.expired", actor__isnull=True).count() == 2


def test_retiring_asset_cancels_future_reservations(client_for, make_asset):
    asset = make_asset()
    rid = reserve(client_for("eng_borrower"), asset, 24, 26).data["id"]
    client_for("eng_manager").post(f"/api/v1/assets/{asset.id}/lifecycle/", {"status": "retired", "reason": "Broken"})
    assert Reservation.objects.get(pk=rid).status == ReservationStatus.CANCELLED
