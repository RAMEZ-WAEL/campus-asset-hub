"""Real multi-connection races against PostgreSQL.

Each worker thread gets its own database connection. A barrier releases them
at the same moment so that the database (exclusion constraint, partial
unique index, row locks) — not luck — decides the outcome.
"""

import datetime as dt
import threading

import pytest
from django.db import connection, connections
from django.utils import timezone

from apps.common.exceptions import DomainError
from apps.loans import services as loans
from apps.loans.models import Loan, LoanStatus
from apps.reservations import services as reservations
from apps.reservations.models import Reservation, ReservationStatus

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.concurrency]

WORKERS = 8
ROUNDS = 10


def race(fn, args_list):
    barrier = threading.Barrier(len(args_list))
    results: list = [None] * len(args_list)

    def run(index, args):
        try:
            barrier.wait(timeout=10)
            results[index] = ("ok", fn(*args))
        except Exception as exc:  # noqa: BLE001
            results[index] = ("err", exc)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=run, args=(i, a)) for i, a in enumerate(args_list)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    return results


def test_postgres_is_the_backend():
    assert connection.vendor == "postgresql"


def test_concurrent_overlapping_reservations_only_one_wins(make_asset, users, depts):
    from apps.organization.models import Membership

    borrowers = []
    for i in range(WORKERS):
        from conftest import make_user

        borrowers.append(make_user(f"racer{i}", eng="borrower"))
    # Several rounds: a single round can pass by luck (this caught an intermittent
    # PostgreSQL deadlock on the exclusion constraint before the asset row lock).
    for round_ in range(ROUNDS):
        asset = make_asset()
        start = timezone.now() + dt.timedelta(days=2 + round_)
        args = [
            (b, asset, start + dt.timedelta(minutes=10 * i), start + dt.timedelta(hours=2, minutes=10 * i), "race")
            for i, b in enumerate(borrowers)
        ]
        results = race(reservations.request_reservation, args)
        ok = [r for r in results if r[0] == "ok"]
        errors = [r[1] for r in results if r[0] == "err"]
        assert len(ok) == 1, results
        assert all(isinstance(e, DomainError) and e.get_codes() == "overlap" for e in errors), errors
        assert Reservation.objects.filter(asset=asset, status=ReservationStatus.PENDING).count() == 1
    assert Membership.objects.filter(role="borrower").count() >= WORKERS


def test_concurrent_adjacent_reservations_all_succeed(make_asset, users):
    from conftest import make_user

    borrowers = [make_user(f"adj{i}", eng="borrower") for i in range(4)]
    asset = make_asset()
    start = (timezone.now() + dt.timedelta(days=3)).replace(second=0, microsecond=0)
    args = [
        (b, asset, start + dt.timedelta(hours=i), start + dt.timedelta(hours=i + 1), "slot")
        for i, b in enumerate(borrowers)
    ]
    results = race(reservations.request_reservation, args)
    assert all(r[0] == "ok" for r in results), results


def test_concurrent_loans_for_same_asset_only_one_wins(make_asset, users):
    from conftest import make_user

    borrowers = [make_user(f"loaner{i}", eng="borrower") for i in range(WORKERS)]
    staff = users["eng_staff"]
    for _ in range(ROUNDS):
        asset = make_asset()
        due = timezone.now() + dt.timedelta(days=1)
        results = race(loans.issue_loan, [(staff, asset, b, due) for b in borrowers])
        ok = [r for r in results if r[0] == "ok"]
        assert len(ok) == 1, results
        assert all(isinstance(r[1], DomainError) for r in results if r[0] == "err"), results
        assert Loan.objects.filter(asset=asset, status=LoanStatus.ACTIVE).count() == 1


def test_concurrent_approve_and_reject_single_decision(make_asset, users):
    asset = make_asset()
    start = timezone.now() + dt.timedelta(days=1)
    reservation = reservations.request_reservation(
        users["eng_borrower"], asset, start, start + dt.timedelta(hours=1), "decide"
    )
    results = race(
        lambda action, actor: (
            reservations.approve(actor, reservation)
            if action == "approve"
            else reservations.reject(actor, reservation, "No")
        ),
        [("approve", users["eng_staff"]), ("reject", users["eng_staff2"]), ("approve", users["eng_manager"])],
    )
    assert sum(1 for r in results if r[0] == "ok") == 1, results
    reservation.refresh_from_db()
    assert reservation.status in (ReservationStatus.APPROVED, ReservationStatus.REJECTED)


def test_concurrent_return_only_once(make_asset, users):
    loan = loans.issue_loan(
        users["eng_staff"], make_asset(), users["eng_borrower"], timezone.now() + dt.timedelta(days=1)
    )
    results = race(loans.return_loan, [(users["eng_staff"], loan, "good"), (users["eng_staff2"], loan, "good")])
    assert sum(1 for r in results if r[0] == "ok") == 1, results
