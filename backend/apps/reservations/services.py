"""Reservation workflow.

State machine (see ``models.TRANSITIONS``)::

    pending ──approve──▶ approved ──(loan issued)──▶ fulfilled
       │  └──reject──▶ rejected        │
       ├──cancel──▶ cancelled ◀──cancel┘
       └──(start passed)──▶ expired ◀──(end passed, no loan)── approved

Intervals are half-open ``[starts_at, ends_at)`` and stored as timezone-aware
UTC datetimes. Overlaps between *active* (pending/approved) reservations are
rejected by the PostgreSQL exclusion constraint; the service translates the
violation into a 409 response.
"""

from __future__ import annotations

import datetime as dt

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.assets.models import Asset, AssetStatus
from apps.audit import service as audit
from apps.common.db import EXCLUSION_VIOLATION, sqlstate
from apps.common.exceptions import DomainError, InvalidTransition
from apps.organization import access
from apps.organization.models import MembershipRole

from .models import ACTIVE_STATUSES, TRANSITIONS, Reservation, ReservationStatus

START_GRACE = dt.timedelta(minutes=5)


def _lock(reservation: Reservation) -> Reservation:
    """Lock the asset, then the reservation.

    Issuing a loan and retiring an asset lock in that order, so every path must:
    the opposite order deadlocks when both run at once. The asset row is locked
    on its own because ``select_related`` with ``FOR UPDATE`` would lock both
    rows in whatever order the query plan visits them.
    """
    Asset.objects.select_for_update().get(pk=reservation.asset_id)
    return Reservation.objects.select_for_update(of=("self",)).select_related("asset").get(pk=reservation.pk)


def _transition(reservation: Reservation, to: str) -> None:
    if to not in TRANSITIONS[reservation.status]:
        raise InvalidTransition(
            f"A {reservation.get_status_display().lower()} reservation "
            f"cannot become {ReservationStatus(to).label.lower()}."
        )
    reservation.status = to


def _audit(actor, reservation: Reservation, action: str, old: str | None, **meta) -> None:
    audit.record(
        actor=actor,
        action=action,
        entity=reservation,
        label=f"{reservation.asset.inventory_tag} {reservation.starts_at:%Y-%m-%d %H:%M}",
        department_id=reservation.asset.department_id,
        changes={"status": {"from": old, "to": reservation.status}},
        metadata=meta,
    )


def validate_window(starts_at: dt.datetime, ends_at: dt.datetime, now: dt.datetime | None = None) -> None:
    now = now or timezone.now()
    if timezone.is_naive(starts_at) or timezone.is_naive(ends_at):
        raise DomainError("Times must include a timezone offset.", code="invalid")
    if ends_at <= starts_at:
        raise DomainError("The end time must be after the start time.", code="invalid", field="ends_at")
    if starts_at < now - START_GRACE:
        raise DomainError("Reservations cannot start in the past.", code="invalid", field="starts_at")
    if ends_at - starts_at > dt.timedelta(days=settings.CAH_MAX_RESERVATION_DAYS):
        raise DomainError(
            f"Reservations are limited to {settings.CAH_MAX_RESERVATION_DAYS} days.", code="invalid", field="ends_at"
        )


@transaction.atomic
def request_reservation(actor, asset: Asset, starts_at: dt.datetime, ends_at: dt.datetime, purpose: str) -> Reservation:
    from apps.loans.models import Loan, LoanStatus

    # Serialize requests per asset. Without this lock, concurrent inserts that
    # check the exclusion constraint against each other's uncommitted rows can
    # deadlock (SQLSTATE 40P01) instead of failing cleanly with 23P01. It also
    # makes the status/loan checks below consistent with concurrent changes.
    asset = Asset.objects.select_for_update().get(pk=asset.pk)
    access.require_role(actor, asset.department_id, MembershipRole.BORROWER)
    if not purpose.strip():
        raise DomainError("Please describe the purpose of the reservation.", code="invalid", field="purpose")
    validate_window(starts_at, ends_at)
    if asset.status != AssetStatus.IN_SERVICE or not asset.is_loanable:
        raise DomainError("This asset is not available for reservations.", code="unavailable")
    active_loan = Loan.objects.filter(asset=asset, status=LoanStatus.ACTIVE).first()
    if active_loan and active_loan.borrower_id != actor.id and active_loan.due_at > starts_at:
        raise DomainError(
            "This asset is on loan until after the requested start time.", code="conflict", field="starts_at"
        )

    reservation = Reservation(
        asset=asset, requester=actor, purpose=purpose.strip(), starts_at=starts_at, ends_at=ends_at
    )
    try:
        with transaction.atomic():
            reservation.save()
            _audit(actor, reservation, "reservation.requested", None, purpose=reservation.purpose)
    except IntegrityError as exc:
        if sqlstate(exc) == EXCLUSION_VIOLATION:
            raise DomainError(
                "This asset is already reserved during the requested period.", code="overlap", field="starts_at"
            ) from exc
        raise
    return reservation


@transaction.atomic
def approve(actor, reservation: Reservation) -> Reservation:
    reservation = _lock(reservation)
    access.require_role(actor, reservation.asset.department_id, MembershipRole.STAFF)
    if reservation.requester_id == actor.id and not actor.has_global_access:
        raise DomainError("You cannot approve your own reservation.", code="self_approval")
    if reservation.asset.status != AssetStatus.IN_SERVICE:
        raise DomainError("The asset is not in service, so this reservation cannot be approved.")
    if not reservation.asset.is_loanable:
        raise DomainError("The asset is no longer available for loans, so this reservation cannot be approved.")
    if reservation.ends_at <= timezone.now():
        raise DomainError("This reservation has already ended.")
    old = reservation.status
    _transition(reservation, ReservationStatus.APPROVED)
    reservation.decided_by = actor
    reservation.decided_at = timezone.now()
    reservation.save(update_fields=["status", "decided_by", "decided_at", "updated_at"])
    _audit(actor, reservation, "reservation.approved", old)
    return reservation


@transaction.atomic
def reject(actor, reservation: Reservation, reason: str) -> Reservation:
    reservation = _lock(reservation)
    access.require_role(actor, reservation.asset.department_id, MembershipRole.STAFF)
    if not reason or not reason.strip():
        raise DomainError("A rejection reason is required.", code="invalid", field="reason")
    old = reservation.status
    _transition(reservation, ReservationStatus.REJECTED)
    reservation.decided_by = actor
    reservation.decided_at = timezone.now()
    reservation.rejection_reason = reason.strip()[:500]
    reservation.save(update_fields=["status", "decided_by", "decided_at", "rejection_reason", "updated_at"])
    _audit(actor, reservation, "reservation.rejected", old, reason=reservation.rejection_reason)
    return reservation


@transaction.atomic
def cancel(actor, reservation: Reservation, reason: str = "") -> Reservation:
    reservation = _lock(reservation)
    is_owner = reservation.requester_id == actor.id
    if not is_owner:
        access.require_role(actor, reservation.asset.department_id, MembershipRole.STAFF)
    if reservation.status == ReservationStatus.APPROVED and reservation.ends_at <= timezone.now():
        raise DomainError("This reservation has already ended.")
    old = reservation.status
    _transition(reservation, ReservationStatus.CANCELLED)
    reservation.cancelled_by = actor
    reservation.cancelled_at = timezone.now()
    reservation.save(update_fields=["status", "cancelled_by", "cancelled_at", "updated_at"])
    _audit(actor, reservation, "reservation.cancelled", old, reason=reason)
    return reservation


def mark_fulfilled(actor, reservation: Reservation) -> None:
    """Called inside the loan-issue transaction."""
    old = reservation.status
    _transition(reservation, ReservationStatus.FULFILLED)
    reservation.save(update_fields=["status", "updated_at"])
    _audit(actor, reservation, "reservation.fulfilled", old)


def cancel_future_for_asset(asset: Asset, *, actor, reason: str) -> int:
    """Cancel active reservations that have not ended (asset left service)."""
    now = timezone.now()
    count = 0
    for reservation in (
        Reservation.objects.select_for_update(of=("self",))
        .select_related("asset")
        .filter(asset=asset, status__in=ACTIVE_STATUSES, ends_at__gt=now)
        .order_by("pk")
    ):
        old = reservation.status
        reservation.status = ReservationStatus.CANCELLED
        reservation.cancelled_by = actor
        reservation.cancelled_at = now
        reservation.save(update_fields=["status", "cancelled_by", "cancelled_at", "updated_at"])
        _audit(actor, reservation, "reservation.cancelled", old, reason=reason, automatic=True)
        count += 1
    return count


@transaction.atomic
def expire_stale(now: dt.datetime | None = None) -> int:
    """Pending requests whose start has passed, and approved reservations
    that ended without a loan, become ``expired``. Idempotent."""
    now = now or timezone.now()
    # Only the reservation rows are locked, and rows somebody else is working on
    # are skipped until the next run, so this job never blocks a user.
    stale = (
        Reservation.objects.select_for_update(skip_locked=True, of=("self",))
        .select_related("asset")
        .filter(
            Q(status=ReservationStatus.PENDING, starts_at__lte=now)
            | Q(status=ReservationStatus.APPROVED, ends_at__lte=now)
        )
    )
    count = 0
    for reservation in stale:
        old = reservation.status
        reservation.status = ReservationStatus.EXPIRED
        reservation.save(update_fields=["status", "updated_at"])
        _audit(None, reservation, "reservation.expired", old)
        count += 1
    return count
