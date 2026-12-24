"""Loan check-out / check-in workflow.

Concurrency: every operation that changes an asset's loan state first locks
the asset row (``SELECT ... FOR UPDATE``). A partial unique index
(``loan_one_active_per_asset``) is the final guarantee that one physical
asset never has two active loans, even if a code path forgets the lock.
"""

from __future__ import annotations

import datetime as dt
import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.assets.models import Asset, AssetStatus
from apps.audit import service as audit
from apps.common.db import UNIQUE_VIOLATION, sqlstate
from apps.common.exceptions import DomainError, InvalidTransition
from apps.organization import access
from apps.organization.models import MembershipRole
from apps.reservations import services as reservation_services
from apps.reservations.models import ACTIVE_STATUSES, Reservation, ReservationStatus

from .models import Condition, Loan, LoanStatus

logger = logging.getLogger(__name__)


def _audit(actor, loan: Loan, action: str, old: str | None, **meta) -> None:
    audit.record(
        actor=actor,
        action=action,
        entity=loan,
        label=f"{loan.asset.inventory_tag} → {loan.borrower.username}",
        department_id=loan.asset.department_id,
        changes={"status": {"from": old, "to": loan.status}} if old != loan.status else {},
        metadata=meta,
    )


def _check_due(issued_at: dt.datetime, due_at: dt.datetime) -> None:
    if timezone.is_naive(due_at):
        raise DomainError("The due date must include a timezone offset.", code="invalid", field="due_at")
    if due_at <= issued_at:
        raise DomainError("The due date must be in the future.", code="invalid", field="due_at")
    if due_at - issued_at > dt.timedelta(days=settings.CAH_MAX_LOAN_DAYS):
        raise DomainError(f"Loans are limited to {settings.CAH_MAX_LOAN_DAYS} days.", code="invalid", field="due_at")


@transaction.atomic
def issue_loan(
    actor,
    asset: Asset,
    borrower,
    due_at: dt.datetime,
    checkout_condition: str = Condition.GOOD,
    checkout_notes: str = "",
    reservation: Reservation | None = None,
) -> Loan:
    asset = Asset.objects.select_for_update().get(pk=asset.pk)
    access.require_role(actor, asset.department_id, MembershipRole.STAFF)
    now = timezone.now()

    if asset.status != AssetStatus.IN_SERVICE or not asset.is_loanable:
        raise DomainError("This asset is not available for loans.", code="unavailable")
    if borrower.pk == actor.pk and not actor.has_global_access and reservation is None:
        # Separation of duties: staff can't check equipment out to themselves
        # unless a colleague approved a reservation for it.
        raise DomainError("Ask a colleague to issue loans to yourself.", code="self_issue", field="borrower")
    if not borrower.is_active or not access.is_member(borrower, asset.department_id):
        raise DomainError("The borrower must be an active member of the asset's department.", field="borrower")
    if Loan.objects.filter(asset=asset, status=LoanStatus.ACTIVE).exists():
        raise DomainError("This asset is already on loan.", code="already_loaned")
    _check_due(now, due_at)

    if reservation is not None:
        reservation = Reservation.objects.select_for_update().get(pk=reservation.pk)
        if reservation.asset_id != asset.id or reservation.requester_id != borrower.id:
            raise DomainError("The reservation does not match this asset and borrower.", field="reservation")
        if reservation.status != ReservationStatus.APPROVED:
            raise DomainError("Only approved reservations can be fulfilled.", field="reservation")
        if not (reservation.starts_at - reservation_services.START_GRACE * 6 <= now < reservation.ends_at):
            raise DomainError("The reservation is not current.", field="reservation")

    # Someone else's active reservation in [now, due_at) blocks the loan.
    conflicting = (
        Reservation.objects.filter(asset=asset, status__in=ACTIVE_STATUSES, starts_at__lt=due_at, ends_at__gt=now)
        .exclude(requester=borrower)
        .order_by("starts_at")
        .first()
    )
    if conflicting is not None:
        raise DomainError(
            f"Another user has reserved this asset from {timezone.localtime(conflicting.starts_at):%Y-%m-%d %H:%M}. "
            "Choose an earlier due date.",
            code="reserved",
            field="due_at",
        )
    if reservation is None:
        # Borrowers collecting equipment they reserved: link automatically.
        reservation = (
            Reservation.objects.select_for_update()
            .filter(
                asset=asset,
                requester=borrower,
                status=ReservationStatus.APPROVED,
                starts_at__lte=now + reservation_services.START_GRACE * 6,
                ends_at__gt=now,
            )
            .first()
        )

    loan = Loan(
        asset=asset,
        borrower=borrower,
        issued_by=actor,
        issued_at=now,
        due_at=due_at,
        checkout_condition=checkout_condition,
        checkout_notes=checkout_notes,
        reservation=reservation,
    )
    try:
        with transaction.atomic():
            loan.save()
    except IntegrityError as exc:
        if sqlstate(exc) == UNIQUE_VIOLATION:
            raise DomainError("This asset is already on loan.", code="already_loaned") from exc
        raise
    if reservation is not None:
        reservation_services.mark_fulfilled(actor, reservation)
    _audit(actor, loan, "loan.issued", None, due_at=due_at, reservation=reservation.pk if reservation else None)
    return loan


def _lock_active(loan: Loan) -> Loan:
    loan = Loan.objects.select_for_update(of=("self",)).select_related("asset", "borrower").get(pk=loan.pk)
    if loan.status != LoanStatus.ACTIVE:
        raise InvalidTransition("This loan is already closed.")
    return loan


@transaction.atomic
def return_loan(actor, loan: Loan, return_condition: str, return_notes: str = "") -> Loan:
    Asset.objects.select_for_update().get(pk=loan.asset_id)
    loan = _lock_active(loan)
    access.require_role(actor, loan.asset.department_id, MembershipRole.STAFF)
    if return_condition not in Condition.values:
        raise DomainError("Choose the condition of the returned asset.", code="invalid", field="return_condition")
    now = timezone.now()
    loan.status = LoanStatus.RETURNED
    loan.closed_at = now
    loan.closed_by = actor
    loan.return_condition = return_condition
    loan.return_notes = return_notes
    loan.save(update_fields=["status", "closed_at", "closed_by", "return_condition", "return_notes", "updated_at"])
    _audit(actor, loan, "loan.returned", LoanStatus.ACTIVE, return_condition=return_condition, late=now > loan.due_at)
    if return_condition == Condition.DAMAGED:
        from apps.maintenance import services as maintenance

        maintenance.open_ticket(
            actor,
            loan.asset,
            title=f"Damage reported on return of loan #{loan.pk}",
            description=return_notes or "Asset returned in damaged condition.",
            priority="high",
            takes_asset_out_of_service=True,
        )
    return loan


@transaction.atomic
def extend_loan(actor, loan: Loan, due_at: dt.datetime, reason: str = "") -> Loan:
    Asset.objects.select_for_update().get(pk=loan.asset_id)
    loan = _lock_active(loan)
    access.require_role(actor, loan.asset.department_id, MembershipRole.STAFF)
    _check_due(loan.issued_at, due_at)
    if due_at <= timezone.now():
        raise DomainError("The new due date must be in the future.", code="invalid", field="due_at")
    if due_at <= loan.due_at:
        raise DomainError("The new due date must be later than the current one.", code="invalid", field="due_at")
    conflict = (
        Reservation.objects.filter(
            asset=loan.asset, status__in=ACTIVE_STATUSES, starts_at__lt=due_at, ends_at__gt=timezone.now()
        )
        .exclude(requester=loan.borrower)
        .exists()
    )
    if conflict:
        raise DomainError("Another user's reservation overlaps the extended period.", code="reserved", field="due_at")
    old_due = loan.due_at
    loan.due_at = due_at
    loan.overdue_notified_at = None
    loan.reminder_sent_at = None
    loan.save(update_fields=["due_at", "overdue_notified_at", "reminder_sent_at", "updated_at"])
    audit.record(
        actor=actor,
        action="loan.extended",
        entity=loan,
        department_id=loan.asset.department_id,
        changes={"due_at": {"from": old_due.isoformat(), "to": due_at.isoformat()}},
        metadata={"reason": reason},
    )
    return loan


@transaction.atomic
def mark_lost(actor, loan: Loan, notes: str) -> Loan:
    asset = Asset.objects.select_for_update().get(pk=loan.asset_id)
    loan = _lock_active(loan)
    access.require_role(actor, asset.department_id, MembershipRole.MANAGER)
    if not notes.strip():
        raise DomainError("Describe what happened before marking a loan lost.", code="invalid", field="notes")
    now = timezone.now()
    loan.status = LoanStatus.LOST
    loan.closed_at = now
    loan.closed_by = actor
    loan.return_notes = notes
    loan.save(update_fields=["status", "closed_at", "closed_by", "return_notes", "updated_at"])
    old_status = asset.status
    asset.status = AssetStatus.LOST
    asset.status_changed_at = now
    asset.save(update_fields=["status", "status_changed_at", "updated_at"])
    reservation_services.cancel_future_for_asset(asset, actor=actor, reason="Asset reported lost.")
    _audit(actor, loan, "loan.lost", LoanStatus.ACTIVE, notes=notes)
    audit.record(
        actor=actor,
        action="asset.status_changed",
        entity=asset,
        changes={"status": {"from": old_status, "to": AssetStatus.LOST}},
        metadata={"reason": f"Loan #{loan.pk} marked lost"},
    )
    return loan


# --- background processing -------------------------------------------------


def _one_line(text: str) -> str:
    """Mail headers cannot contain line breaks, but an imported asset name can."""
    return " ".join(text.split())


def _notify_once(pk: int, field: str, now: dt.datetime, *, subject: str, body: str, action: str) -> bool:
    """Send one message about a loan at most once, and never lose it.

    The loan is claimed with a conditional UPDATE, so two workers never send the
    same message. If sending fails the claim is released and the next run tries
    again; the other loans in this run are not affected.
    """
    claimed = Loan.objects.filter(pk=pk, status=LoanStatus.ACTIVE, **{f"{field}__isnull": True}).update(**{field: now})
    if not claimed:
        return False
    loan = Loan.objects.select_related("asset", "borrower").get(pk=pk)
    if loan.borrower.email:
        name = _one_line(loan.asset.name)
        due = f"{timezone.localtime(loan.due_at):%Y-%m-%d %H:%M %Z}"
        try:
            send_mail(
                subject=subject.format(name=name),
                message=(
                    f"Hello {loan.borrower.display_name},\n\n"
                    + body.format(tag=loan.asset.inventory_tag, name=name, due=due)
                    + "\n"
                ),
                from_email=None,
                recipient_list=[loan.borrower.email],
            )
        except Exception:
            logger.exception("Could not send %s for loan %s; it will be retried", action, pk)
            Loan.objects.filter(pk=pk, **{field: now}).update(**{field: None})
            return False
    audit.record(
        actor=None,
        action=action,
        entity=loan,
        department_id=loan.asset.department_id,
        metadata={"due_at": loan.due_at},
    )
    return True


def send_due_reminders(now: dt.datetime | None = None) -> int:
    """Email borrowers whose loans fall due within the reminder window."""
    now = now or timezone.now()
    candidates = Loan.objects.filter(
        status=LoanStatus.ACTIVE,
        reminder_sent_at__isnull=True,
        due_at__gt=now,
        due_at__lte=now + settings.CAH_DUE_REMINDER_WINDOW,
    ).values_list("pk", flat=True)
    return sum(
        _notify_once(
            pk,
            "reminder_sent_at",
            now,
            subject="Reminder: {name} is due soon",
            body="{tag} ({name}) is due back on {due}.",
            action="loan.reminder_sent",
        )
        for pk in list(candidates)
    )


def process_overdue(now: dt.datetime | None = None) -> int:
    """Record and notify newly overdue loans once. Overdue loans stay active."""
    now = now or timezone.now()
    candidates = Loan.objects.filter(
        status=LoanStatus.ACTIVE, due_at__lte=now, overdue_notified_at__isnull=True
    ).values_list("pk", flat=True)
    return sum(
        _notify_once(
            pk,
            "overdue_notified_at",
            now,
            subject="Overdue: {name}",
            body="{tag} ({name}) was due on {due}. Please return it as soon as possible.",
            action="loan.overdue",
        )
        for pk in list(candidates)
    )
