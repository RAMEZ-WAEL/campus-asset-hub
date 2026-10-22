from django.conf import settings
from django.db import models

from apps.common.models import TimeStampedModel


class Department(TimeStampedModel):
    """An organizational boundary. All assets and memberships belong to one.

    Deletion policy: departments are never hard-deleted once they own data
    (assets use PROTECT); deactivate them instead.
    """

    code = models.SlugField(max_length=32, unique=True)
    name = models.CharField(max_length=160, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class MembershipRole(models.TextChoices):
    BORROWER = "borrower", "Borrower"
    STAFF = "staff", "Staff"
    MANAGER = "manager", "Department manager"


ROLE_RANK = {MembershipRole.BORROWER: 1, MembershipRole.STAFF: 2, MembershipRole.MANAGER: 3}


class Membership(TimeStampedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships")
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=16, choices=MembershipRole.choices)

    class Meta:
        ordering = ["department__name", "user__username"]
        constraints = [
            models.UniqueConstraint(fields=["user", "department"], name="organization_membership_unique"),
            models.CheckConstraint(
                condition=models.Q(role__in=[r.value for r in MembershipRole]),
                name="organization_membership_role_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user} @ {self.department} ({self.role})"
