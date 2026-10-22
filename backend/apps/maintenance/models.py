from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.common.models import TimeStampedModel


class MaintenanceStatus(models.TextChoices):
    OPEN = "open", "Open"
    IN_PROGRESS = "in_progress", "In progress"
    ON_HOLD = "on_hold", "On hold"
    RESOLVED = "resolved", "Resolved"
    CANCELLED = "cancelled", "Cancelled"


class MaintenancePriority(models.TextChoices):
    LOW = "low", "Low"
    MEDIUM = "medium", "Medium"
    HIGH = "high", "High"
    CRITICAL = "critical", "Critical"


OPEN_STATUSES = (MaintenanceStatus.OPEN, MaintenanceStatus.IN_PROGRESS, MaintenanceStatus.ON_HOLD)

TRANSITIONS: dict[str, set[str]] = {
    MaintenanceStatus.OPEN: {
        MaintenanceStatus.IN_PROGRESS,
        MaintenanceStatus.ON_HOLD,
        MaintenanceStatus.RESOLVED,
        MaintenanceStatus.CANCELLED,
    },
    MaintenanceStatus.IN_PROGRESS: {
        MaintenanceStatus.ON_HOLD,
        MaintenanceStatus.RESOLVED,
        MaintenanceStatus.CANCELLED,
    },
    MaintenanceStatus.ON_HOLD: {
        MaintenanceStatus.IN_PROGRESS,
        MaintenanceStatus.RESOLVED,
        MaintenanceStatus.CANCELLED,
    },
    MaintenanceStatus.RESOLVED: set(),
    MaintenanceStatus.CANCELLED: set(),
}


class MaintenanceTicket(TimeStampedModel):
    asset = models.ForeignKey("assets.Asset", on_delete=models.PROTECT, related_name="maintenance_tickets")
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    priority = models.CharField(max_length=10, choices=MaintenancePriority.choices, default=MaintenancePriority.MEDIUM)
    status = models.CharField(max_length=12, choices=MaintenanceStatus.choices, default=MaintenanceStatus.OPEN)
    takes_asset_out_of_service = models.BooleanField(
        default=True, help_text="While open, the asset is placed in maintenance and cannot be loaned."
    )
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="assigned_tickets"
    )
    cost = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    resolution_notes = models.TextField(blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(cost__isnull=True) | Q(cost__gte=0), name="maintenance_cost_non_negative"
            ),
            models.CheckConstraint(
                condition=Q(status__in=[s.value for s in MaintenanceStatus]), name="maintenance_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(priority__in=[p.value for p in MaintenancePriority]), name="maintenance_priority_valid"
            ),
        ]
        indexes = [models.Index(fields=["asset", "status"], name="maintenance_asset_status_idx")]

    def __str__(self) -> str:
        return f"MT-{self.pk} {self.title}"

    @property
    def department_id(self) -> int:
        return self.asset.department_id

    @property
    def is_open(self) -> bool:
        return self.status in OPEN_STATUSES


class MaintenanceStatusChange(models.Model):
    ticket = models.ForeignKey(MaintenanceTicket, on_delete=models.CASCADE, related_name="history")
    from_status = models.CharField(max_length=12, choices=MaintenanceStatus.choices, blank=True)
    to_status = models.CharField(max_length=12, choices=MaintenanceStatus.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self) -> str:
        return f"{self.ticket_id}: {self.from_status or '-'} -> {self.to_status}"
