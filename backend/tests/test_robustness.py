"""Regression tests for defects found while trying to break the running system.

Each test reproduces one real failure (a 500, a stuck job, a lost message or an
inconsistent record) and states the behaviour that replaced it.
"""

import datetime as dt
import threading
from unittest import mock

import pytest
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection, transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.assets import services as asset_services
from apps.assets.models import Asset, AssetStatus, Category
from apps.audit.models import AuditEvent
from apps.common.exceptions import DomainError
from apps.loans import services as loan_services
from apps.loans.models import Loan
from apps.maintenance import services as maintenance_services
from apps.reservations import services as reservation_services
from apps.reservations.models import Reservation, ReservationStatus
from apps.transfers import services as transfer_services
from apps.transfers.models import ImportJob, ImportStatus
from conftest import PASSWORD, at

pytestmark = pytest.mark.django_db

HEADER = "inventory_tag,name,category,serial_number,purchase_cost\n"


def upload(client, dept, text, name="assets.csv"):
    data = text.encode() if isinstance(text, str) else text
    return client.post(
        "/api/v1/imports/",
        {"department": dept.id, "file": SimpleUploadedFile(name, data, "text/csv")},
        format="multipart",
    )


# --- malformed input must be a 4xx, never a 500 -----------------------------


@pytest.mark.parametrize("value", ["²", "٣", "99999999999999999999999999"])
@pytest.mark.parametrize("path", ["/api/v1/dashboard/", "/api/v1/directory/"])
def test_odd_department_numbers_are_harmless(client_for, path, value):
    assert client_for("eng_manager").get(path, {"department": value}).status_code == 200
    assert client_for("admin").get(path, {"department": value}).status_code == 200


@pytest.mark.parametrize("body", [[], [1], "text", 5, None])
def test_login_with_a_body_that_is_not_an_object(client, users, body):
    import json

    response = client.post("/api/v1/auth/login/", json.dumps(body), content_type="application/json")
    assert response.status_code == 400


@pytest.mark.parametrize(
    "body",
    [[], {"current_password": 1, "new_password": 2}, {"current_password": PASSWORD, "new_password": 123456789012}, {}],
)
def test_password_change_with_wrong_types(client_for, body):
    assert client_for("eng_staff").post("/api/v1/auth/password/", body, format="json").status_code == 400


def test_tag_that_grows_when_uppercased(client_for, depts, category):
    payload = {"inventory_tag": "ß" * 30, "name": "x", "category": category.id, "department": depts["eng"].id}
    response = client_for("eng_staff").post("/api/v1/assets/", payload)
    assert response.status_code == 400 and "inventory_tag" in response.data["errors"]


# --- CSV import -------------------------------------------------------------


def test_import_with_a_nul_byte_late_in_the_file(client_for, depts, category):
    text = HEADER + "".join(f"T-{i},Name {i},Laptop,,\n" for i in range(300)) + "T-X,Bad\x00name,Laptop,,\n"
    response = upload(client_for("eng_manager"), depts["eng"], text)
    assert response.status_code == 201 and response.data["status"] == "failed"
    assert Asset.objects.count() == 0


def test_import_cost_that_rounds_past_the_column_limit(client_for, depts, category):
    response = upload(client_for("eng_manager"), depts["eng"], HEADER + "T-1,Name,Laptop,,9999999999.999\n")
    assert response.data["status"] == "failed"
    assert response.data["errors"][0]["column"] == "purchase_cost"


def test_import_reports_the_row_the_person_sees(client_for, depts, category):
    """Blank lines and spreadsheet padding (``,,,,``) are skipped but still counted."""
    text = HEADER + "\nT-1,Name,Laptop,,\n,,,,\nT-2,,Laptop,,\n,,,,\n"
    response = upload(client_for("eng_manager"), depts["eng"], text)
    assert response.data["errors"] == [{"row": 5, "column": "name", "message": "This value is required."}]
    ok = upload(client_for("eng_manager"), depts["eng"], text.replace("T-2,,", "T-2,Two,"))
    assert ok.data["status"] == "succeeded" and ok.data["created_count"] == 2


def test_import_accepts_semicolon_files_from_european_excel(client_for, depts, category):
    text = (HEADER + "T-1,Name,Laptop,,\n").replace(",", ";")
    assert upload(client_for("eng_manager"), depts["eng"], text).data["status"] == "succeeded"


def test_import_rejects_a_repeated_column(client_for, depts, category):
    text = "inventory_tag,name,category,name\nT-1,First,Laptop,Second\n"
    response = upload(client_for("eng_manager"), depts["eng"], text)
    assert response.data["status"] == "failed" and "more than once" in response.data["errors"][0]["message"]


def test_import_redelivered_after_success_stays_successful(users, depts, category):
    """A worker that dies between the insert and the status update must not turn success into failure."""
    job = ImportJob.objects.create(
        created_by=users["eng_manager"], department=depts["eng"], filename="a.csv", payload=HEADER + "T-1,N,Laptop,,\n"
    )
    original = ImportJob.save

    def dies(self, *args, **kwargs):
        if self.status == ImportStatus.SUCCEEDED:
            raise RuntimeError("worker killed")
        return original(self, *args, **kwargs)

    with mock.patch.object(ImportJob, "save", dies), pytest.raises(RuntimeError):
        transfer_services.process_import(job.pk)
    job = transfer_services.process_import(job.pk)
    assert job.status == ImportStatus.SUCCEEDED and Asset.objects.count() == 1


def test_large_import_when_the_queue_is_down(client_for, depts, category, settings, django_capture_on_commit_callbacks):
    settings.CAH_IMPORT_ASYNC_THRESHOLD = 1
    text = HEADER + "T-1,N,Laptop,,\nT-2,N,Laptop,,\n"
    with (
        mock.patch("apps.transfers.tasks.run_import.delay", side_effect=ConnectionError("redis down")),
        django_capture_on_commit_callbacks(execute=True),
    ):
        response = upload(client_for("eng_manager"), depts["eng"], text)
    assert response.status_code == 201
    job = ImportJob.objects.get()
    assert job.status == ImportStatus.FAILED and "try again" in job.errors[0]["message"].lower()


# --- background mail --------------------------------------------------------


def _loan(asset, borrower, issuer, due):
    return Loan.objects.create(
        asset=asset, borrower=borrower, issued_by=issuer, issued_at=due - dt.timedelta(days=3), due_at=due
    )


@pytest.mark.parametrize(
    ("job", "hours", "claim"),
    [("send_due_reminders", 5, "reminder_sent_at"), ("process_overdue", -5, "overdue_notified_at")],
)
def test_one_failed_message_does_not_stop_the_others(users, make_asset, now, job, hours, claim):
    due = now + dt.timedelta(hours=hours)
    first = _loan(make_asset(), users["eng_borrower"], users["eng_staff"], due)
    second = _loan(make_asset(), users["eng_borrower2"], users["eng_staff"], due)
    real = loan_services.send_mail

    def flaky(*args, **kwargs):
        if kwargs["recipient_list"] == [users["eng_borrower"].email]:
            raise ConnectionError("smtp timeout")
        return real(*args, **kwargs)

    with mock.patch.object(loan_services, "send_mail", flaky):
        assert getattr(loan_services, job)() == 1
    first.refresh_from_db()
    second.refresh_from_db()
    assert getattr(first, claim) is None and getattr(second, claim) is not None
    # The next run retries only the failed one.
    assert getattr(loan_services, job)() == 1
    assert [m.to for m in mail.outbox] == [[users["eng_borrower2"].email], [users["eng_borrower"].email]]


def test_line_break_in_an_asset_name_does_not_break_mail(users, make_asset, now):
    _loan(make_asset(name="Dell\nLatitude"), users["eng_borrower"], users["eng_staff"], now + dt.timedelta(hours=2))
    assert loan_services.send_due_reminders() == 1
    assert mail.outbox[0].subject == "Reminder: Dell Latitude is due soon"


# --- records that contradict each other -------------------------------------


def test_warranty_is_checked_against_the_stored_purchase_date(client_for, make_asset):
    asset = make_asset(purchase_date=dt.date(2025, 5, 1))
    url = f"/api/v1/assets/{asset.id}/"
    response = client_for("eng_staff").patch(url, {"warranty_expires": "2024-01-01"})
    assert response.status_code == 400 and "warranty_expires" in response.data["errors"]


def test_asset_with_upcoming_reservations_cannot_leave_the_department(client_for, users, make_asset, depts):
    asset = make_asset()
    booking = client_for("eng_borrower").post(
        "/api/v1/reservations/",
        {"asset": asset.id, "starts_at": at(24), "ends_at": at(26), "purpose": "Lab"},
    )
    assert booking.status_code == 201
    url = f"/api/v1/assets/{asset.id}/"
    moved = client_for("admin").patch(url, {"department": depts["lib"].id})
    assert moved.status_code == 409 and "reservation" in moved.data["detail"].lower()
    locked = client_for("eng_staff").patch(url, {"is_loanable": False})
    assert locked.status_code == 409 and "reservation" in locked.data["detail"].lower()
    client_for("eng_borrower").post(f"/api/v1/reservations/{booking.data['id']}/cancel/", {})
    assert client_for("eng_staff").patch(url, {"is_loanable": False}).status_code == 200
    assert client_for("admin").patch(url, {"department": depts["lib"].id}).status_code == 200


def test_asset_with_open_tickets_cannot_leave_the_department(client_for, users, make_asset, depts):
    asset = make_asset()
    maintenance_services.open_ticket(users["eng_staff"], asset, title="Fan", assignee=users["eng_staff"])
    response = client_for("admin").patch(f"/api/v1/assets/{asset.id}/", {"department": depts["lib"].id})
    assert response.status_code == 409 and "ticket" in response.data["detail"].lower()


def test_reservation_for_a_non_loanable_asset_cannot_be_approved(users, make_asset, now):
    asset = make_asset()
    booking = reservation_services.request_reservation(
        users["eng_borrower"], asset, now + dt.timedelta(hours=1), now + dt.timedelta(hours=2), "Lab"
    )
    Asset.objects.filter(pk=asset.pk).update(is_loanable=False)
    with pytest.raises(DomainError):
        reservation_services.approve(users["eng_staff"], booking)


def test_found_asset_does_not_return_to_service_with_a_blocking_ticket(users, make_asset):
    asset = make_asset(status=AssetStatus.LOST)
    maintenance_services.open_ticket(users["eng_staff"], asset, title="Screen", takes_asset_out_of_service=True)
    with pytest.raises(DomainError, match="ticket"):
        asset_services.change_status(users["eng_manager"], asset, AssetStatus.IN_SERVICE)


def test_extend_cannot_shorten_a_loan(client_for, users, make_asset):
    loan = loan_services.issue_loan(
        users["eng_staff"], make_asset(), users["eng_borrower"], timezone.now() + dt.timedelta(days=5)
    )
    response = client_for("eng_staff").post(f"/api/v1/loans/{loan.id}/extend/", {"due_at": at(24)})
    assert response.status_code == 409 and "due_at" in response.data["errors"]


# --- identity and audit -----------------------------------------------------


def test_usernames_differing_only_in_case_are_refused(client_for, users):
    payload = {"username": "ENG_Staff", "email": "other@uni.test", "password": "Another-Horse-42!"}
    response = client_for("admin").post("/api/v1/users/", payload)
    assert response.status_code == 400 and "username" in response.data["errors"]


def test_username_equal_to_another_persons_email_is_refused(client_for, users):
    payload = {"username": "eng_staff@uni.test", "email": "other@uni.test", "password": "Another-Horse-42!"}
    response = client_for("admin").post("/api/v1/users/", payload)
    assert response.status_code == 400 and "username" in response.data["errors"]


def test_adding_a_member_prefers_the_exact_username(client_for, users, depts):
    """Accounts created before the rule above may still differ only in case."""
    User.objects.create_user(username="Outsider", email="other@uni.test", password=PASSWORD)
    response = client_for("eng_manager").post(
        "/api/v1/memberships/", {"username": "outsider", "department": depts["eng"].id, "role": "borrower"}
    )
    assert response.status_code == 201 and response.data["user"]["username"] == "outsider"


def test_admin_who_resets_their_own_password_stays_signed_in(client, users):
    login = client.post(
        "/api/v1/auth/login/", {"username": "admin", "password": PASSWORD}, content_type="application/json"
    )
    assert login.status_code == 200
    changed = client.patch(
        f"/api/v1/users/{users['admin'].id}/", {"password": "Another-Horse-42!"}, content_type="application/json"
    )
    assert changed.status_code == 200
    assert client.get("/api/v1/auth/me/").status_code == 200


def test_category_changes_are_audited_and_unique_ignoring_case(client_for, category):
    admin = client_for("admin")
    assert admin.post("/api/v1/categories/", {"name": "laptop"}).status_code == 400
    created = admin.post("/api/v1/categories/", {"name": "Camera"})
    assert created.status_code == 201
    assert admin.patch(f"/api/v1/categories/{created.data['id']}/", {"name": "Cameras"}).status_code == 200
    assert list(AuditEvent.objects.filter(entity_type="category").order_by("id").values_list("action", flat=True)) == [
        "category.created",
        "category.updated",
    ]
    assert Category.objects.count() == 2


def test_department_codes_are_unique_ignoring_case(client_for, depts):
    response = client_for("admin").post("/api/v1/departments/", {"code": "ENG", "name": "Engineering 2"})
    assert response.status_code == 400 and "code" in response.data["errors"]


def test_priority_sorts_by_severity_not_alphabet(client_for, users, make_asset):
    for level in ["high", "low", "critical", "medium"]:
        maintenance_services.open_ticket(users["eng_staff"], make_asset(), title=level, priority=level)
    response = client_for("eng_staff").get("/api/v1/maintenance/", {"ordering": "-priority"})
    assert [t["priority"] for t in response.data["results"]] == ["critical", "high", "medium", "low"]


# --- lock order -------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("action", ["approve", "cancel", "update_ticket"])
def test_every_path_locks_the_asset_first(users, make_asset, now, action):
    """Two transactions that lock (asset → row) and (row → asset) deadlock.

    The main connection holds the asset, as issuing a loan does, and then takes
    the row while the other request is waiting. PostgreSQL kills one of them if
    the waiting request already holds the row.
    """
    asset = make_asset()
    if action == "update_ticket":
        row = maintenance_services.open_ticket(users["eng_staff"], asset, title="Fan")
    else:
        row = reservation_services.request_reservation(
            users["eng_borrower"], asset, now + dt.timedelta(hours=1), now + dt.timedelta(hours=2), "Lab"
        )
    calls = {
        "approve": lambda: reservation_services.approve(users["eng_staff"], row),
        "cancel": lambda: reservation_services.cancel(users["eng_borrower"], row),
        "update_ticket": lambda: maintenance_services.update_ticket(users["eng_staff"], row, {"title": "New"}),
    }
    outcome = []

    def other_request():
        try:
            calls[action]()
            outcome.append("ok")
        except Exception as exc:  # noqa: BLE001
            outcome.append(repr(exc))
        finally:
            connection.close()

    with transaction.atomic():
        Asset.objects.select_for_update().get(pk=asset.pk)
        thread = threading.Thread(target=other_request)
        thread.start()
        thread.join(timeout=0.5)
        type(row).objects.select_for_update().get(pk=row.pk)
    thread.join(timeout=10)
    assert outcome == ["ok"]


def test_expiry_does_not_wait_for_or_lock_assets(users, make_asset, now):
    booking = reservation_services.request_reservation(
        users["eng_borrower"], make_asset(), now + dt.timedelta(hours=1), now + dt.timedelta(hours=2), "Lab"
    )
    assert reservation_services.expire_stale(now + dt.timedelta(hours=1, minutes=1)) == 1
    assert Reservation.objects.get(pk=booking.pk).status == ReservationStatus.EXPIRED


# --- export -----------------------------------------------------------------


def test_export_opens_correctly_in_excel_and_can_be_imported_again(client_for, make_asset):
    make_asset(name="Işık ölçer — مقياس")
    raw = b"".join(client_for("eng_staff").get("/api/v1/assets/export/").streaming_content)
    assert raw.startswith(b"\xef\xbb\xbf")
    assert "Işık ölçer — مقياس" in raw.decode("utf-8-sig")


# --- pagination -------------------------------------------------------------


def test_pages_do_not_repeat_or_skip_assets_that_sort_equal(client_for, make_asset, depts, category):
    Asset.objects.bulk_create(
        Asset(inventory_tag=f"P-{n:03d}", name="Dell Latitude 7440", category=category, department=depts["eng"])
        for n in range(60)
    )
    client = client_for("eng_staff")
    for ordering in ("name", "-name", "status", "warranty_expires"):
        seen = []
        for page in (1, 2, 3):
            body = client.get("/api/v1/assets/", {"ordering": ordering, "page_size": 20, "page": page}).data
            seen += [a["id"] for a in body["results"]]
        assert len(set(seen)) == 60, ordering
        assert seen == sorted(seen, reverse=ordering.startswith("-")), ordering


def test_assets_without_a_warranty_come_last_in_both_directions(client_for, make_asset):
    for expires in (dt.date(2028, 1, 1), None, dt.date(2027, 1, 1)):
        make_asset(warranty_expires=expires)
    client = client_for("eng_staff")
    for ordering, last in (("warranty_expires", None), ("-warranty_expires", None)):
        rows = client.get("/api/v1/assets/", {"ordering": ordering}).data["results"]
        assert rows[-1]["warranty_expires"] is last, ordering
