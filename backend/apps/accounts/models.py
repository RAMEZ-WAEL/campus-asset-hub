from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower


class User(AbstractUser):
    """Application user.

    ``is_system_admin`` is the application-level super role. Department-scoped
    roles live on :class:`apps.organization.models.Membership`. Users are
    deactivated rather than deleted so that history keeps its references.
    """

    email = models.EmailField("email address")
    is_system_admin = models.BooleanField(default=False)

    class Meta:
        ordering = ["username"]
        constraints = [
            models.UniqueConstraint(Lower("email"), name="accounts_user_email_ci_unique"),
        ]

    @property
    def has_global_access(self) -> bool:
        return bool(self.is_active and (self.is_system_admin or self.is_superuser))

    @property
    def display_name(self) -> str:
        full = self.get_full_name().strip()
        return full or self.username
