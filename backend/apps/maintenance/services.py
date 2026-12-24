"""Maintenance tickets.

A ticket with ``takes_asset_out_of_service`` puts an in-service asset into
``in_maintenance`` while it is open. When the last such ticket closes, the
asset returns to ``in_service``. Asset rows are locked during these changes.
"""

from __future__ import annotations

from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.assets.models import Asset, AssetStatus
from apps.audit import service as audit
from apps.common.exceptions import DomainError, InvalidTransition
from apps.organization import access
from apps.organization.models import MembershipRole

from .models import (
    OPEN_STATUSES,
    TRANSITIONS,
    MaintenancePriority,
    MaintenanceStatus,
    MaintenanceStatusChange,
    MaintenanceTicket,
)

UPDATABLE = ["title", "description", "priority", "assignee", "cost"]


def _validate_assignee(assignee, department_id: int) -> None:
    if assignee is not None and not access.has_role(assignee, department_id, MembershipRole.STAFF):
        raise DomainError("The assignee must be staff in the asset's department.", field="assignee")


def _set_asset_status(actor, asset: Asset, new_status: str, reason: str) -> None:
    old = asset.status
    if old == new_status:
        return
    asset.status = new_status
    asset.status_changed_at = timezone.now()
    asset.save(update_fields=["status", "status_changed_at", "updated_at"])
    audit.record(
        actor=actor,
        action="asset.status_changed",
        entity=asset,
        changes={"status": {"from": old, "to": new_status}},
        metadata={"reason": reason},
    )


@transaction.atomic
def open_ticket(
    actor,
    asset: Asset,
    *,
    title: str,
    description: str = "",
    priority: str = MaintenancePriority.MEDIUM,
    takes_asset_out_of_service: bool = True,
    assignee=None,
) -> MaintenanceTicket:
    from apps.loans.models import Loan, LoanStatus

    asset = Asset.objects.select_for_update().get(pk=asset.pk)
    access.require_role(actor, asset.department_id, MembershipRole.BORROWER)
    is_staff = access.has_role(actor, asset.department_id, MembershipRole.STAFF)
    if not is_staff:
        # Borrowers may report problems but cannot take equipment offline or assign work.
        takes_asset_out_of_service = False
        assignee = None
    if asset.status in (AssetStatus.RETIRED, AssetStatus.DISPOSED):
        raise DomainError("Retired or disposed assets cannot receive maintenance tickets.")
    if not title.strip():
        raise DomainError("A title is required.", code="invalid", field="title")
    _validate_assignee(assignee, asset.department_id)
    if takes_asset_out_of_service and Loan.objects.filter(asset=asset, status=LoanStatus.ACTIVE).exists():
        raise DomainError(
            "The asset is on loan. Return it before taking it out of service.",
            field="takes_asset_out_of_service",
        )

    ticket = MaintenanceTicket.objects.create(
        asset=asset,
        title=title.strip(),
        description=description,
        priority=priority,
        takes_asset_out_of_service=takes_asset_out_of_service,
        reporter=actor,
        assignee=assignee,
    )
    MaintenanceStatusChange.objects.create(ticket=ticket, from_status="", to_status=ticket.status, actor=actor)
    audit.record(
        actor=actor,
        action="maintenance.opened",
        entity=ticket,
        department_id=asset.department_id,
        metadata={"asset": asset.inventory_tag, "priority": priority, "out_of_service": takes_asset_out_of_service},
    )
    if takes_asset_out_of_service and asset.status == AssetStatus.IN_SERVICE:
        _set_asset_status(actor, asset, AssetStatus.IN_MAINTENANCE, f"Maintenance ticket #{ticket.pk} opened")
    return ticket


@transaction.atomic
def update_ticket(actor, ticket: MaintenanceTicket, data: dict[str, Any]) -> MaintenanceTicket:
    # Asset first, then ticket: the same order as ``transition``.
    Asset.objects.select_for_update().get(pk=ticket.asset_id)
    ticket = MaintenanceTicket.objects.select_for_update(of=("self",)).select_related("asset").get(pk=ticket.pk)
    access.require_role(actor, ticket.asset.department_id, MembershipRole.STAFF)
    if not ticket.is_open:
        raise DomainError("Closed tickets cannot be edited.")
    if "assignee" in data:
        _validate_assignee(data["assignee"], ticket.asset.department_id)
    before = audit.snapshot(ticket, UPDATABLE)
    for key in UPDATABLE:
        if key in data:
            setattr(ticket, key, data[key])
    ticket.save()
    changes = audit.diff(before, audit.snapshot(ticket, UPDATABLE))
    if changes:
        audit.record(
            actor=actor,
            action="maintenance.updated",
            entity=ticket,
            department_id=ticket.asset.department_id,
            changes=changes,
        )
    return ticket


@transaction.atomic
def transition(
    actor,
    ticket: MaintenanceTicket,
    to_status: str,
    *,
    note: str = "",
    resolution_notes: str = "",
    cost=None,
) -> MaintenanceTicket:
    asset = Asset.objects.select_for_update().get(pk=ticket.asset_id)
    ticket = MaintenanceTicket.objects.select_for_update().get(pk=ticket.pk)
    access.require_role(actor, asset.department_id, MembershipRole.STAFF)
    if to_status not in TRANSITIONS.get(ticket.status, set()):
        raise InvalidTransition(f"A ticket cannot move from '{ticket.status}' to '{to_status}'.")
    if to_status == MaintenanceStatus.RESOLVED and not (resolution_notes or ticket.resolution_notes).strip():
        raise DomainError(
            "Describe the resolution before closing the ticket.", code="invalid", field="resolution_notes"
        )

    old = ticket.status
    now = timezone.now()
    ticket.status = to_status
    if to_status == MaintenanceStatus.IN_PROGRESS and ticket.started_at is None:
        ticket.started_at = now
    if resolution_notes:
        ticket.resolution_notes = resolution_notes
    if cost is not None:
        if cost < 0:
            raise DomainError("Cost cannot be negative.", code="invalid", field="cost")
        ticket.cost = cost
    if to_status not in OPEN_STATUSES:
        ticket.closed_at = now
    ticket.save()
    MaintenanceStatusChange.objects.create(ticket=ticket, from_status=old, to_status=to_status, actor=actor, note=note)
    audit.record(
        actor=actor,
        action="maintenance.status_changed",
        entity=ticket,
        department_id=asset.department_id,
        changes={"status": {"from": old, "to": to_status}},
        metadata={"note": note},
    )

    if to_status not in OPEN_STATUSES and asset.status == AssetStatus.IN_MAINTENANCE:
        still_blocking = MaintenanceTicket.objects.filter(
            asset=asset, status__in=OPEN_STATUSES, takes_asset_out_of_service=True
        ).exists()
        if not still_blocking:
            _set_asset_status(actor, asset, AssetStatus.IN_SERVICE, f"Maintenance ticket #{ticket.pk} closed")
    return ticket
