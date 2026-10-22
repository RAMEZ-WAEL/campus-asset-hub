import datetime as dt

import pytest
from django.core import mail
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.assets.models import AssetStatus
from apps.audit.models import AuditEvent
from apps.loans import services
from apps.loans.models import Loan, LoanStatus
from apps.maintenance.models import MaintenanceTicket
from apps.reservations import services as reservations
from apps.reservations.models import ReservationStatus
from conftest import at

pytestmark = pytest.mark.django_db


def issue(client, asset, borrower, hours=48, **extra):
    return client.post("/api/v1/loans/", {"asset": asset.id, "borrower": borrower.id, "due_at": at(hours), **extra})


def test_issue_and_return(client_for, make_asset, users):
    asset = make_asset()
    response = issue(client_for("eng_staff"), asset, users["eng_borrower"])
    assert response.status_code == 201, response.data
    loan_id = response.data["id"]
    assert response.data["status"] == "active" and response.data["is_overdue"] is False
    detail = client_for("eng_staff").get(f"/api/v1/assets/{asset.id}/").data
    assert detail["is_available"] is False and detail["has_active_loan"] is True

    returned = client_for("eng_staff").post(
        f"/api/v1/loans/{loan_id}/return/", {"return_condition": "good", "return_notes": "All fine"}
    )
    assert returned.status_code == 200
    assert returned.data["status"] == "returned" and returned.data["closed_by"]["username"] == "eng_staff"
    assert client_for("eng_staff").get(f"/api/v1/assets/{asset.id}/").data["is_available"] is True
    assert set(AuditEvent.objects.filter(entity_type="loan").values_list("action", flat=True)) == {
        "loan.issued",
        "loan.returned",
    }
    # second return is an invalid transition
    again = client_for("eng_staff").post(f"/api/v1/loans/{loan_id}/return/", {"return_condition": "good"})
    assert again.status_code == 409


def test_second_active_loan_rejected(client_for, make_asset, users):
    asset = make_asset()
    assert issue(client_for("eng_staff"), asset, users["eng_borrower"]).status_code == 201
    response = issue(client_for("eng_staff"), asset, users["eng_borrower2"])
    assert response.status_code == 409 and response.data["code"] == "already_loaned"


def test_db_unique_active_loan_constraint(make_asset, users):
    asset = make_asset()
    now = timezone.now()
    common = {"asset": asset, "issued_by": users["eng_staff"], "issued_at": now, "due_at": now + dt.timedelta(days=1)}
    Loan.objects.create(borrower=users["eng_borrower"], **common)
    with pytest.raises(IntegrityError), transaction.atomic():
        Loan.objects.create(borrower=users["eng_borrower2"], **common)
    # closed loans don't count
    Loan.objects.create(borrower=users["eng_borrower2"], status=LoanStatus.RETURNED, closed_at=now, **common)


def test_db_check_closed_at_matches_status(make_asset, users):
    now = timezone.now()
    with pytest.raises(IntegrityError), transaction.atomic():
        Loan.objects.create(
            asset=make_asset(),
            borrower=users["eng_borrower"],
            issued_by=users["eng_staff"],
            issued_at=now,
            due_at=now + dt.timedelta(days=1),
            status=LoanStatus.RETURNED,
        )


def test_only_staff_of_department_can_issue(client_for, make_asset, users):
    asset = make_asset()
    assert issue(client_for("eng_borrower"), asset, users["eng_borrower"]).status_code == 403
    assert issue(client_for("lib_staff"), asset, users["eng_borrower"]).status_code == 400  # asset not visible


def test_borrower_must_be_department_member(client_for, make_asset, users):
    response = issue(client_for("eng_staff"), make_asset(), users["lib_borrower"])
    assert response.status_code == 409 and "borrower" in response.data["errors"]


def test_cannot_loan_unavailable_asset(client_for, make_asset, users):
    for kwargs in ({"status": AssetStatus.IN_MAINTENANCE}, {"is_loanable": False}, {"status": AssetStatus.RETIRED}):
        assert issue(client_for("eng_staff"), make_asset(**kwargs), users["eng_borrower"]).status_code == 409


def test_due_date_validation(client_for, make_asset, users):
    asset = make_asset()
    assert issue(client_for("eng_staff"), asset, users["eng_borrower"], hours=-1).status_code == 409
    assert issue(client_for("eng_staff"), asset, users["eng_borrower"], hours=24 * 200).status_code == 409


def test_someone_elses_reservation_blocks_loan(client_for, make_asset, users):
    asset = make_asset()
    now = timezone.now()
    reservations.request_reservation(
        users["eng_borrower2"], asset, now + dt.timedelta(hours=24), now + dt.timedelta(hours=26), "x"
    )
    response = issue(client_for("eng_staff"), asset, users["eng_borrower"], hours=30)
    assert response.status_code == 409 and response.data["code"] == "reserved"
    assert issue(client_for("eng_staff"), asset, users["eng_borrower"], hours=20).status_code == 201


def test_loan_fulfils_borrowers_own_approved_reservation(client_for, make_asset, users):
    asset = make_asset()
    now = timezone.now()
    reservation = reservations.request_reservation(
        users["eng_borrower"], asset, now + dt.timedelta(minutes=2), now + dt.timedelta(hours=4), "Field trip"
    )
    reservations.approve(users["eng_staff"], reservation)
    response = issue(client_for("eng_staff"), asset, users["eng_borrower"], hours=4)
    assert response.status_code == 201
    assert response.data["reservation"] == reservation.id
    reservation.refresh_from_db()
    assert reservation.status == ReservationStatus.FULFILLED


def test_borrower_sees_only_own_loans_and_cannot_return(client_for, make_asset, users):
    loan = services.issue_loan(
        users["eng_staff"], make_asset(), users["eng_borrower"], timezone.now() + dt.timedelta(days=1)
    )
    services.issue_loan(users["eng_staff"], make_asset(), users["eng_borrower2"], timezone.now() + dt.timedelta(days=1))
    data = client_for("eng_borrower").get("/api/v1/loans/").data
    assert data["count"] == 1 and data["results"][0]["can_manage"] is False
    assert (
        client_for("eng_borrower").post(f"/api/v1/loans/{loan.id}/return/", {"return_condition": "good"}).status_code
        == 403
    )
    assert client_for("lib_staff").get(f"/api/v1/loans/{loan.id}/").status_code == 404


def test_overdue_filter_and_flag(client_for, make_asset, users):
    loan = services.issue_loan(
        users["eng_staff"], make_asset(), users["eng_borrower"], timezone.now() + dt.timedelta(hours=1)
    )
    Loan.objects.filter(pk=loan.pk).update(
        issued_at=timezone.now() - dt.timedelta(days=3), due_at=timezone.now() - dt.timedelta(days=1)
    )
    data = client_for("eng_staff").get("/api/v1/loans/?overdue=true").data
    assert data["count"] == 1 and data["results"][0]["is_overdue"] is True
    assert data["results"][0]["status"] == "active"  # overdue loans stay active


def test_process_overdue_is_idempotent_and_notifies_once(make_asset, users):
    loan = services.issue_loan(
        users["eng_staff"], make_asset(), users["eng_borrower"], timezone.now() + dt.timedelta(hours=1)
    )
    later = timezone.now() + dt.timedelta(hours=2)
    assert services.process_overdue(later) == 1
    assert services.process_overdue(later) == 0
    assert len(mail.outbox) == 1 and "Overdue" in mail.outbox[0].subject
    assert AuditEvent.objects.filter(action="loan.overdue", entity_id=str(loan.pk)).count() == 1
    loan.refresh_from_db()
    assert loan.status == LoanStatus.ACTIVE


def test_due_reminders_once_per_loan(make_asset, users):
    services.issue_loan(
        users["eng_staff"], make_asset(), users["eng_borrower"], timezone.now() + dt.timedelta(hours=10)
    )
    services.issue_loan(users["eng_staff"], make_asset(), users["eng_borrower2"], timezone.now() + dt.timedelta(days=5))
    assert services.send_due_reminders() == 1
    assert services.send_due_reminders() == 0
    assert len(mail.outbox) == 1 and mail.outbox[0].to == ["eng_borrower@uni.test"]


def test_celery_tasks_run(make_asset, users):
    from apps.loans import tasks

    services.issue_loan(users["eng_staff"], make_asset(), users["eng_borrower"], timezone.now() + dt.timedelta(hours=3))
    assert tasks.send_due_reminders.delay().get() == 1
    assert tasks.process_overdue_loans.delay().get() == 0


def test_extend_resets_notifications(client_for, make_asset, users):
    loan = services.issue_loan(
        users["eng_staff"], make_asset(), users["eng_borrower"], timezone.now() + dt.timedelta(hours=1)
    )
    services.send_due_reminders()
    response = client_for("eng_staff").post(f"/api/v1/loans/{loan.id}/extend/", {"due_at": at(72), "reason": "Thesis"})
    assert response.status_code == 200
    loan.refresh_from_db()
    assert loan.reminder_sent_at is None
    assert AuditEvent.objects.filter(action="loan.extended").exists()


def test_extend_blocked_by_reservation(client_for, make_asset, users):
    asset = make_asset()
    loan = services.issue_loan(
        users["eng_staff"], asset, users["eng_borrower"], timezone.now() + dt.timedelta(hours=10)
    )
    now = timezone.now()
    reservations.request_reservation(
        users["eng_borrower2"], asset, now + dt.timedelta(hours=20), now + dt.timedelta(hours=22), "x"
    )
    response = client_for("eng_staff").post(f"/api/v1/loans/{loan.id}/extend/", {"due_at": at(30)})
    assert response.status_code == 409


def test_mark_lost_requires_manager_and_updates_asset(client_for, make_asset, users):
    asset = make_asset()
    loan = services.issue_loan(users["eng_staff"], asset, users["eng_borrower"], timezone.now() + dt.timedelta(hours=1))
    url = f"/api/v1/loans/{loan.id}/mark-lost/"
    assert client_for("eng_staff").post(url, {"notes": "gone"}).status_code == 403
    response = client_for("eng_manager").post(url, {"notes": "Not returned after 30 days"})
    assert response.status_code == 200 and response.data["status"] == "lost"
    asset.refresh_from_db()
    assert asset.status == AssetStatus.LOST


def test_damaged_return_opens_maintenance_ticket(client_for, make_asset, users):
    asset = make_asset()
    loan = services.issue_loan(users["eng_staff"], asset, users["eng_borrower"], timezone.now() + dt.timedelta(hours=5))
    client_for("eng_staff").post(
        f"/api/v1/loans/{loan.id}/return/", {"return_condition": "damaged", "return_notes": "Cracked screen"}
    )
    ticket = MaintenanceTicket.objects.get(asset=asset)
    assert ticket.priority == "high" and "Cracked screen" in ticket.description
    asset.refresh_from_db()
    assert asset.status == AssetStatus.IN_MAINTENANCE


def test_borrower_cannot_be_spoofed_into_issued_by(client_for, make_asset, users):
    response = issue(
        client_for("eng_staff"), make_asset(), users["eng_borrower"], issued_by=users["admin"].id, status="returned"
    )
    assert response.data["issued_by"]["username"] == "eng_staff" and response.data["status"] == "active"
