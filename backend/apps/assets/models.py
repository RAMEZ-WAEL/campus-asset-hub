from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower, Upper

from apps.common.models import TimeStampedModel


class Category(TimeStampedModel):
    name = models.CharField(max_length=80, unique=True)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self) -> str:
        return self.name


class AssetStatus(models.TextChoices):
    """Operational status. Availability for loans is derived separately."""

    IN_SERVICE = "in_service", "In service"
    IN_MAINTENANCE = "in_maintenance", "In maintenance"
    LOST = "lost", "Lost"
    RETIRED = "retired", "Retired"
    DISPOSED = "disposed", "Disposed"


# Manual lifecycle transitions (POST /assets/{id}/lifecycle/). Moving into and
# out of IN_MAINTENANCE is owned by the maintenance service, and LOST can also
# be reached through the loan "mark lost" workflow.
LIFECYCLE_TRANSITIONS: dict[str, set[str]] = {
    AssetStatus.IN_SERVICE: {AssetStatus.RETIRED, AssetStatus.LOST},
    AssetStatus.IN_MAINTENANCE: {AssetStatus.RETIRED},
    AssetStatus.LOST: {AssetStatus.IN_SERVICE, AssetStatus.RETIRED},
    AssetStatus.RETIRED: {AssetStatus.IN_SERVICE, AssetStatus.DISPOSED},
    AssetStatus.DISPOSED: set(),
}


class Asset(TimeStampedModel):
    """A physical item tracked by a department.

    Deletion policy: assets are never hard-deleted through the API. Retire or
    dispose them so that loans, reservations, maintenance and audit history
    keep their references (child tables use PROTECT).
    """

    inventory_tag = models.CharField(max_length=40)
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="assets")
    manufacturer = models.CharField(max_length=120, blank=True)
    model_number = models.CharField(max_length=120, blank=True)
    serial_number = models.CharField(max_length=120, blank=True)
    department = models.ForeignKey("organization.Department", on_delete=models.PROTECT, related_name="assets")
    building = models.CharField(max_length=120, blank=True)
    room = models.CharField(max_length=60, blank=True)
    purchase_date = models.DateField(null=True, blank=True)
    purchase_cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    warranty_expires = models.DateField(null=True, blank=True)
    custodian = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="custodied_assets"
    )
    status = models.CharField(max_length=20, choices=AssetStatus.choices, default=AssetStatus.IN_SERVICE)
    is_loanable = models.BooleanField(
        default=True, help_text="Whether borrowers may reserve or borrow this asset when it is in service."
    )
    notes = models.TextField(blank=True)
    status_changed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["inventory_tag"]
        constraints = [
            models.UniqueConstraint(Upper("inventory_tag"), name="assets_asset_tag_ci_unique"),
            models.UniqueConstraint(
                Lower("serial_number"),
                condition=~Q(serial_number=""),
                name="assets_asset_serial_ci_unique_nonempty",
            ),
            models.CheckConstraint(
                condition=Q(purchase_cost__isnull=True) | Q(purchase_cost__gte=0),
                name="assets_asset_cost_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(status__in=[s.value for s in AssetStatus]), name="assets_asset_status_valid"
            ),
            models.CheckConstraint(condition=~Q(inventory_tag=""), name="assets_asset_tag_not_empty"),
        ]
        indexes = [
            models.Index(fields=["department", "status"], name="assets_dept_status_idx"),
            models.Index(fields=["category"], name="assets_category_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.inventory_tag} · {self.name}"

    @property
    def is_operational(self) -> bool:
        return self.status == AssetStatus.IN_SERVICE
