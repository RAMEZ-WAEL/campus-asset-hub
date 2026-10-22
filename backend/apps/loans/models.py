from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.common.models import TimeStampedModel


class LoanStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    RETURNED = "returned", "Returned"
    LOST = "lost", "Lost"


class Condition(models.TextChoices):
    EXCELLENT = "excellent", "Excellent"
    GOOD = "good", "Good"
    FAIR = "fair", "Fair"
    DAMAGED = "damaged", "Damaged"


class Loan(TimeStampedModel):
    """Physical check-out of an asset to a borrower.

    "Overdue" is not a status: it is an *active* loan whose ``due_at`` is in
    the past. A loan stays active until it is returned or an authorized user
    marks it lost. A partial unique index guarantees at most one active loan
    per asset.
    """

    asset = models.ForeignKey("assets.Asset", on_delete=models.PROTECT, related_name="loans")
    borrower = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="loans")
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    reservation = models.OneToOneField(
        "reservations.Reservation", null=True, blank=True, on_delete=models.PROTECT, related_name="loan"
    )
    status = models.CharField(max_length=12, choices=LoanStatus.choices, default=LoanStatus.ACTIVE)
    issued_at = models.DateTimeField()
    due_at = models.DateTimeField()
    checkout_condition = models.CharField(max_length=12, choices=Condition.choices, default=Condition.GOOD)
    checkout_notes = models.TextField(blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    return_condition = models.CharField(max_length=12, choices=Condition.choices, blank=True)
    return_notes = models.TextField(blank=True)
    reminder_sent_at = models.DateTimeField(null=True, blank=True)
    overdue_notified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-issued_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["asset"], condition=Q(status="active"), name="loan_one_active_per_asset"),
            models.CheckConstraint(condition=Q(due_at__gt=models.F("issued_at")), name="loan_due_after_issue"),
            models.CheckConstraint(
                condition=(Q(status="active") & Q(closed_at__isnull=True))
                | (~Q(status="active") & Q(closed_at__isnull=False)),
                name="loan_closed_at_matches_status",
            ),
            models.CheckConstraint(condition=Q(status__in=[s.value for s in LoanStatus]), name="loan_status_valid"),
        ]
        indexes = [
            models.Index(fields=["status", "due_at"], name="loan_status_due_idx"),
            models.Index(fields=["borrower", "status"], name="loan_borrower_idx"),
        ]

    def __str__(self) -> str:
        return f"Loan #{self.pk} {self.asset_id} → {self.borrower_id}"

    @property
    def department_id(self) -> int:
        return self.asset.department_id
