"""Asset inventory business rules."""

from __future__ import annotations

from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Q, QuerySet
from django.utils import timezone

from apps.audit import service as audit
from apps.common.db import constraint_name
from apps.common.exceptions import DomainError, InvalidTransition
from apps.organization import access
from apps.organization.models import MembershipRole

from .models import LIFECYCLE_TRANSITIONS, Asset, AssetStatus

EDITABLE_FIELDS = [
    "inventory_tag",
    "name",
    "description",
    "category",
    "manufacturer",
    "model_number",
    "serial_number",
    "department",
    "building",
    "room",
    "purchase_date",
    "purchase_cost",
    "warranty_expires",
    "custodian",
    "is_loanable",
    "notes",
]

UNIQUE_MESSAGES = {
    "assets_asset_tag_ci_unique": ("inventory_tag", "An asset with this inventory tag already exists."),
    "assets_asset_serial_ci_unique_nonempty": ("serial_number", "An asset with this serial number already exists."),
}


def with_availability(queryset: QuerySet[Asset]) -> QuerySet[Asset]:
    """Annotate ``has_active_loan`` and ``is_available``.

    Available means: in service, loanable, and not currently checked out.
    """
    from apps.loans.models import Loan, LoanStatus

    active_loan = Loan.objects.filter(asset=OuterRef("pk"), status=LoanStatus.ACTIVE)
    return queryset.annotate(has_active_loan=Exists(active_loan)).annotate(
        is_available=Q(status=AssetStatus.IN_SERVICE, is_loanable=True, has_active_loan=False)
    )


def is_available(asset: Asset) -> bool:
    from apps.loans.models import Loan, LoanStatus

    return (
        asset.status == AssetStatus.IN_SERVICE
        and asset.is_loanable
        and not Loan.objects.filter(asset=asset, status=LoanStatus.ACTIVE).exists()
    )


def _translate_integrity(exc: IntegrityError) -> DomainError:
    name = constraint_name(exc)
    if name in UNIQUE_MESSAGES:
        field, message = UNIQUE_MESSAGES[name]
        err = DomainError(message, code="duplicate", field=field)
        return err
    return DomainError("The asset conflicts with existing data.")


def _validate_custodian(custodian, department_id: int) -> None:
    if custodian is not None and not access.is_member(custodian, department_id) and not custodian.has_global_access:
        raise DomainError("The custodian must be a member of the asset's department.", field="custodian")


def _has_upcoming_reservations(asset: Asset) -> bool:
    from apps.reservations.models import ACTIVE_STATUSES

    return asset.reservations.filter(status__in=ACTIVE_STATUSES, ends_at__gt=timezone.now()).exists()


def _open_ticket_statuses():
    from apps.maintenance.models import OPEN_STATUSES

    return OPEN_STATUSES


@transaction.atomic
def create_asset(actor, data: dict[str, Any]) -> Asset:
    department = data["department"]
    access.require_role(actor, department.id, MembershipRole.STAFF)
    _validate_custodian(data.get("custodian"), department.id)
    asset = Asset(**{k: v for k, v in data.items() if k in EDITABLE_FIELDS})
    asset.status = AssetStatus.IN_SERVICE
    asset.status_changed_at = timezone.now()
    try:
        with transaction.atomic():
            asset.save()
    except IntegrityError as exc:
        raise _translate_integrity(exc) from exc
    audit.record(
        actor=actor,
        action="asset.created",
        entity=asset,
        changes=audit.diff({}, audit.snapshot(asset, EDITABLE_FIELDS + ["status"])),
    )
    return asset


@transaction.atomic
def update_asset(actor, asset: Asset, data: dict[str, Any]) -> Asset:
    asset = Asset.objects.select_for_update().get(pk=asset.pk)
    access.require_role(actor, asset.department_id, MembershipRole.STAFF)
    new_department = data.get("department")
    if new_department is not None and new_department.id != asset.department_id:
        # Moving inventory between departments needs authority over both sides.
        access.require_role(actor, asset.department_id, MembershipRole.MANAGER)
        access.require_role(actor, new_department.id, MembershipRole.MANAGER)
        from apps.loans.models import Loan, LoanStatus

        if Loan.objects.filter(asset=asset, status=LoanStatus.ACTIVE).exists():
            raise DomainError("Return the active loan before moving the asset to another department.")
        if _has_upcoming_reservations(asset):
            raise DomainError(
                "This asset has upcoming reservations. Cancel them before moving it to another department.",
                field="department",
            )
        if asset.maintenance_tickets.filter(status__in=_open_ticket_statuses()).exists():
            raise DomainError(
                "Close or cancel the open maintenance tickets before moving the asset.", field="department"
            )
    if asset.is_loanable and data.get("is_loanable") is False and _has_upcoming_reservations(asset):
        raise DomainError(
            "This asset has upcoming reservations. Cancel them before making it unavailable for loans.",
            field="is_loanable",
        )
    before = audit.snapshot(asset, EDITABLE_FIELDS)
    for key, value in data.items():
        if key in EDITABLE_FIELDS:
            setattr(asset, key, value)
    _validate_custodian(asset.custodian, asset.department_id)
    try:
        with transaction.atomic():
            asset.save()
    except IntegrityError as exc:
        raise _translate_integrity(exc) from exc
    changes = audit.diff(before, audit.snapshot(asset, EDITABLE_FIELDS))
    if changes:
        audit.record(actor=actor, action="asset.updated", entity=asset, changes=changes)
    return asset


@transaction.atomic
def change_status(actor, asset: Asset, new_status: str, reason: str = "") -> Asset:
    """Manual lifecycle change (retire, dispose, reinstate, mark lost/found)."""
    from apps.loans.models import Loan, LoanStatus
    from apps.maintenance.models import OPEN_STATUSES, MaintenanceTicket

    asset = Asset.objects.select_for_update().get(pk=asset.pk)
    access.require_role(actor, asset.department_id, MembershipRole.MANAGER)
    if new_status not in LIFECYCLE_TRANSITIONS.get(asset.status, set()):
        raise InvalidTransition(f"An asset cannot move from '{asset.status}' to '{new_status}'.")
    if Loan.objects.filter(asset=asset, status=LoanStatus.ACTIVE).exists():
        raise DomainError("This asset is on loan. Return it, or mark the loan lost, first.")
    if new_status in (AssetStatus.RETIRED, AssetStatus.DISPOSED, AssetStatus.LOST) and (
        MaintenanceTicket.objects.filter(asset=asset, status__in=OPEN_STATUSES).exists()
    ):
        raise DomainError("Close or cancel the open maintenance tickets for this asset first.")
    if (
        new_status == AssetStatus.IN_SERVICE
        and MaintenanceTicket.objects.filter(
            asset=asset, status__in=OPEN_STATUSES, takes_asset_out_of_service=True
        ).exists()
    ):
        raise DomainError("An open maintenance ticket keeps this asset out of service. Close the ticket first.")
    if new_status in (AssetStatus.RETIRED, AssetStatus.DISPOSED) and not reason.strip():
        raise DomainError("A reason is required to retire or dispose of an asset.", field="reason")

    old = asset.status
    asset.status = new_status
    asset.status_changed_at = timezone.now()
    asset.save(update_fields=["status", "status_changed_at", "updated_at"])
    cancelled = 0
    if new_status != AssetStatus.IN_SERVICE:
        from apps.reservations.services import cancel_future_for_asset

        cancelled = cancel_future_for_asset(asset, actor=actor, reason=f"Asset is now {asset.get_status_display()}.")
    audit.record(
        actor=actor,
        action="asset.status_changed",
        entity=asset,
        changes={"status": {"from": old, "to": new_status}},
        metadata={"reason": reason, "cancelled_reservations": cancelled},
    )
    return asset
