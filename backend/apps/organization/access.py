"""Single source of truth for department-scoped authorization.

Rules (see docs/SECURITY.md):

* System administrators (``User.has_global_access``) can act everywhere.
* Everyone else acts only inside departments where they hold a membership,
  with a capability determined by the membership role rank
  (borrower < staff < manager).
* Objects outside the caller's departments are filtered out of querysets so
  they are reported as 404 (no existence leak). Objects inside a department
  where the caller's role is too low produce 403.
"""

from __future__ import annotations

from collections.abc import Iterable

from django.db.models import Q, QuerySet
from rest_framework.exceptions import PermissionDenied

from .models import ROLE_RANK, Department, Membership, MembershipRole


def role_rank(role: str) -> int:
    return ROLE_RANK.get(MembershipRole(role), 0)


def roles_by_department(user) -> dict[int, str]:
    if not user or not user.is_authenticated or not user.is_active:
        return {}
    cache = getattr(user, "_cah_roles_cache", None)
    if cache is None:
        cache = dict(
            Membership.objects.filter(user=user, department__is_active=True).values_list("department_id", "role")
        )
        user._cah_roles_cache = cache
    return cache


def department_ids(user, min_role: str = MembershipRole.BORROWER) -> set[int] | None:
    """Department ids where ``user`` holds at least ``min_role``.

    Returns ``None`` for global access (meaning: no restriction).
    """
    if user.is_authenticated and user.has_global_access:
        return None
    needed = role_rank(min_role)
    return {dept for dept, role in roles_by_department(user).items() if role_rank(role) >= needed}


def scope(queryset: QuerySet, user, min_role: str = MembershipRole.BORROWER, field: str = "department") -> QuerySet:
    ids = department_ids(user, min_role)
    if ids is None:
        return queryset
    return queryset.filter(**{f"{field}__in": ids})


def has_role(user, department_id: int | None, min_role: str) -> bool:
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.has_global_access:
        return True
    if department_id is None:
        return False
    role = roles_by_department(user).get(department_id)
    return role is not None and role_rank(role) >= role_rank(min_role)


def require_role(user, department_id: int | None, min_role: str, message: str | None = None) -> None:
    if not has_role(user, department_id, min_role):
        raise PermissionDenied(message or "You do not have permission to perform this action in this department.")


def is_member(user, department_id: int) -> bool:
    return has_role(user, department_id, MembershipRole.BORROWER)


def visible_departments(user) -> QuerySet[Department]:
    qs = Department.objects.all()
    ids = department_ids(user)
    if ids is None:
        return qs
    return qs.filter(id__in=ids)


def users_q_for_departments(ids: Iterable[int]) -> Q:
    return Q(memberships__department_id__in=list(ids))


def invalidate(user) -> None:
    if hasattr(user, "_cah_roles_cache"):
        del user._cah_roles_cache
