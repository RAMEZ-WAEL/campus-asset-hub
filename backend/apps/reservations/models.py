from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeBoundary, RangeOperators
from django.db import models
from django.db.models import Func, Q

from apps.common.models import TimeStampedModel


class TsTzRange(Func):
    """``tstzrange(starts_at, ends_at, '[)')`` — half-open interval."""

    function = "TSTZRANGE"
    output_field = DateTimeRangeField()


class ReservationStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    CANCELLED = "cancelled", "Cancelled"
    FULFILLED = "fulfilled", "Fulfilled"
    EXPIRED = "expired", "Expired"


# Statuses that hold the asset's time slot. Pending requests hold the slot so
# that two people cannot both be told "your request is waiting" for the same
# interval; first request wins, the reviewer decides.
ACTIVE_STATUSES = (ReservationStatus.PENDING, ReservationStatus.APPROVED)

TRANSITIONS: dict[str, set[str]] = {
    ReservationStatus.PENDING: {
        ReservationStatus.APPROVED,
        ReservationStatus.REJECTED,
        ReservationStatus.CANCELLED,
        ReservationStatus.EXPIRED,
    },
    ReservationStatus.APPROVED: {
        ReservationStatus.CANCELLED,
        ReservationStatus.FULFILLED,
        ReservationStatus.EXPIRED,
    },
    ReservationStatus.REJECTED: set(),
    ReservationStatus.CANCELLED: set(),
    ReservationStatus.FULFILLED: set(),
    ReservationStatus.EXPIRED: set(),
}


class Reservation(TimeStampedModel):
    """A request to use an asset during ``[starts_at, ends_at)``.

    Overlap prevention is enforced by PostgreSQL: a GiST exclusion constraint
    forbids two *active* (pending/approved) reservations of the same asset
    whose half-open ranges overlap. Adjacent intervals (one ends exactly when
    the next starts) do not overlap.
    """

    asset = models.ForeignKey("assets.Asset", on_delete=models.PROTECT, related_name="reservations")
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reservations")
    purpose = models.CharField(max_length=500)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    status = models.CharField(max_length=16, choices=ReservationStatus.choices, default=ReservationStatus.PENDING)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=500, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-starts_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=Q(ends_at__gt=models.F("starts_at")), name="reservation_ends_after_start"),
            models.CheckConstraint(
                condition=Q(status__in=[s.value for s in ReservationStatus]), name="reservation_status_valid"
            ),
            models.CheckConstraint(
                condition=~Q(status=ReservationStatus.REJECTED) | ~Q(rejection_reason=""),
                name="reservation_rejection_has_reason",
            ),
            ExclusionConstraint(
                name="reservation_no_overlap_active",
                expressions=[
                    (TsTzRange("starts_at", "ends_at", RangeBoundary()), RangeOperators.OVERLAPS),
                    ("asset", RangeOperators.EQUAL),
                ],
                condition=Q(status__in=[s.value for s in ACTIVE_STATUSES]),
                violation_error_message="This asset is already reserved during the requested period.",
            ),
        ]
        indexes = [
            models.Index(fields=["asset", "status", "starts_at"], name="reservation_asset_status_idx"),
            models.Index(fields=["requester", "status"], name="reservation_requester_idx"),
        ]

    def __str__(self) -> str:
        return f"Reservation #{self.pk} {self.asset_id} {self.starts_at:%Y-%m-%d %H:%M}"

    @property
    def department_id(self) -> int:
        return self.asset.department_id
