"""Departments and memberships.

* Only system administrators create or edit departments.
* System administrators manage any membership.
* Department managers manage *borrower* and *staff* memberships in their own
  departments. They cannot create, edit or delete manager memberships and
  cannot change their own membership (no self-escalation).
"""

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from rest_framework import exceptions, mixins, serializers, viewsets

from apps.accounts.api import IsSystemAdmin, UserSummarySerializer
from apps.accounts.models import User
from apps.audit import service as audit

from . import access
from .models import Department, Membership, MembershipRole


class DepartmentSerializer(serializers.ModelSerializer):
    my_role = serializers.SerializerMethodField()
    member_count = serializers.IntegerField(read_only=True)
    asset_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Department
        fields = [
            "id",
            "code",
            "name",
            "description",
            "is_active",
            "my_role",
            "member_count",
            "asset_count",
            "created_at",
        ]
        read_only_fields = ["created_at"]

    def validate_code(self, value: str) -> str:
        others = Department.objects.exclude(pk=self.instance.pk) if self.instance else Department.objects.all()
        if others.filter(code__iexact=value).exists():
            raise serializers.ValidationError("A department with this code already exists.")
        return value

    def get_my_role(self, dept) -> str | None:
        user = self.context["request"].user
        if user.has_global_access:
            return "admin"
        return access.roles_by_department(user).get(dept.id)


class DepartmentViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = DepartmentSerializer
    search_fields = ["name", "code"]
    ordering_fields = ["name", "code"]
    filterset_fields = ["is_active"]

    def get_permissions(self):
        if self.action in ("create", "update", "partial_update"):
            return [IsSystemAdmin()]
        return super().get_permissions()

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Department.objects.none()
        qs = access.visible_departments(self.request.user).annotate(
            member_count=Count("memberships", distinct=True), asset_count=Count("assets", distinct=True)
        )
        if not self.request.user.has_global_access:
            qs = qs.filter(is_active=True)
        return qs.order_by("name")

    @transaction.atomic
    def perform_create(self, serializer):
        dept = serializer.save()
        audit.record(actor=self.request.user, action="department.created", entity=dept, department_id=dept.id)

    @transaction.atomic
    def perform_update(self, serializer):
        before = audit.snapshot(serializer.instance, ["code", "name", "description", "is_active"])
        dept = serializer.save()
        changes = audit.diff(before, audit.snapshot(dept, ["code", "name", "description", "is_active"]))
        if changes:
            audit.record(
                actor=self.request.user,
                action="department.updated",
                entity=dept,
                department_id=dept.id,
                changes=changes,
            )


class MembershipSerializer(serializers.ModelSerializer):
    user = UserSummarySerializer(read_only=True)
    user_id = serializers.PrimaryKeyRelatedField(
        source="user", queryset=User.objects.filter(is_active=True), write_only=True, required=False
    )
    username = serializers.CharField(write_only=True, required=False)
    department_name = serializers.CharField(source="department.name", read_only=True)

    class Meta:
        model = Membership
        fields = ["id", "user", "user_id", "username", "department", "department_name", "role", "created_at"]
        read_only_fields = ["created_at"]
        # Uniqueness is enforced by the database constraint (translated to a
        # 400 in perform_create); DRF's validator would demand ``user``.
        validators: list = []

    def validate(self, attrs):
        if self.instance is None:
            username = attrs.pop("username", None)
            if "user" not in attrs:
                if not username:
                    raise serializers.ValidationError({"username": ["Provide a username or user id."]})
                active = User.objects.filter(is_active=True)
                user = active.filter(username=username).first()
                if user is None:
                    matches = list(active.filter(Q(username__iexact=username) | Q(email__iexact=username))[:2])
                    if len(matches) > 1:
                        raise serializers.ValidationError(
                            {"username": ["More than one user matches. Type the username exactly as it is written."]}
                        )
                    user = matches[0] if matches else None
                if user is None:
                    raise serializers.ValidationError({"username": ["No active user matches this username or email."]})
                attrs["user"] = user
        else:
            attrs.pop("username", None)
            attrs.pop("user", None)
            if "department" in attrs and attrs["department"] != self.instance.department:
                raise serializers.ValidationError({"department": ["Memberships cannot be moved between departments."]})
        return attrs


def _authorize_membership_change(actor, department_id: int, roles: set[str], target_user_id: int) -> None:
    if actor.has_global_access:
        return
    access.require_role(actor, department_id, MembershipRole.MANAGER)
    if MembershipRole.MANAGER in roles:
        raise exceptions.PermissionDenied("Only system administrators can grant or change the manager role.")
    if target_user_id == actor.id:
        raise exceptions.PermissionDenied("You cannot change your own membership.")


class MembershipViewSet(viewsets.ModelViewSet):
    serializer_class = MembershipSerializer
    filterset_fields = ["department", "role", "user"]
    search_fields = ["user__username", "user__email", "user__first_name", "user__last_name"]
    ordering_fields = ["user__username", "role", "created_at"]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Membership.objects.none()
        qs = Membership.objects.select_related("user", "department")
        return access.scope(qs, self.request.user, MembershipRole.STAFF)

    @transaction.atomic
    def perform_create(self, serializer):
        data = serializer.validated_data
        _authorize_membership_change(self.request.user, data["department"].id, {data["role"]}, data["user"].id)
        try:
            with transaction.atomic():
                membership = serializer.save()
        except IntegrityError as exc:
            raise exceptions.ValidationError(
                {"username": ["This user is already a member of the department."]}
            ) from exc
        audit.record(
            actor=self.request.user,
            action="membership.created",
            entity=membership,
            label=f"{membership.user.username} → {membership.department.code}",
            department_id=membership.department_id,
            changes={"role": {"from": None, "to": membership.role}},
        )

    @transaction.atomic
    def perform_update(self, serializer):
        membership = serializer.instance
        new_role = serializer.validated_data.get("role", membership.role)
        _authorize_membership_change(
            self.request.user, membership.department_id, {membership.role, new_role}, membership.user_id
        )
        old = membership.role
        membership = serializer.save()
        if old != membership.role:
            audit.record(
                actor=self.request.user,
                action="membership.updated",
                entity=membership,
                label=f"{membership.user.username} → {membership.department.code}",
                department_id=membership.department_id,
                changes={"role": {"from": old, "to": membership.role}},
            )

    @transaction.atomic
    def perform_destroy(self, membership):
        _authorize_membership_change(self.request.user, membership.department_id, {membership.role}, membership.user_id)
        audit.record(
            actor=self.request.user,
            action="membership.deleted",
            entity=membership,
            label=f"{membership.user.username} → {membership.department.code}",
            department_id=membership.department_id,
            changes={"role": {"from": membership.role, "to": None}},
        )
        membership.delete()
