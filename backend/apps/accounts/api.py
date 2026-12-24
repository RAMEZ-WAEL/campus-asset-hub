"""Authentication and user administration endpoints."""

from django.contrib.auth import authenticate, login, logout, password_validation, update_session_auth_hash
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Prefetch, Q
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import mixins, permissions, serializers, status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.common.params import query_id
from apps.organization import access
from apps.organization.models import Membership, MembershipRole

from .models import User
from .throttles import LoginClientThrottle, LoginUsernameThrottle, PasswordChangeThrottle


class MembershipBriefSerializer(serializers.ModelSerializer):
    department_id = serializers.IntegerField(source="department.id")
    department_code = serializers.CharField(source="department.code")
    department_name = serializers.CharField(source="department.name")

    class Meta:
        model = Membership
        fields = ["department_id", "department_code", "department_name", "role"]


class UserSummarySerializer(serializers.ModelSerializer):
    display_name = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = ["id", "username", "display_name", "email"]


class MeSerializer(serializers.ModelSerializer):
    display_name = serializers.CharField(read_only=True)
    memberships = serializers.SerializerMethodField()
    is_system_admin = serializers.BooleanField(source="has_global_access")

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "first_name",
            "last_name",
            "display_name",
            "email",
            "is_system_admin",
            "memberships",
        ]

    @extend_schema_field(MembershipBriefSerializer(many=True))
    def get_memberships(self, user):
        qs = user.memberships.select_related("department").filter(department__is_active=True)
        return MembershipBriefSerializer(qs, many=True).data


class UserAdminSerializer(serializers.ModelSerializer):
    """Used by system administrators only."""

    password = serializers.CharField(
        write_only=True, required=False, min_length=10, max_length=256, style={"input_type": "password"}
    )
    display_name = serializers.CharField(read_only=True)
    memberships = MembershipBriefSerializer(many=True, read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "first_name",
            "last_name",
            "display_name",
            "email",
            "is_active",
            "is_system_admin",
            "password",
            "memberships",
            "date_joined",
            "last_login",
        ]
        read_only_fields = ["date_joined", "last_login"]

    def validate_username(self, value: str) -> str:
        """Usernames identify people when adding members, so they must be unambiguous.

        "Sam" and "sam" would look like the same person, and a username equal to
        somebody else's email would make a lookup by email match two accounts.
        """
        others = User.objects.exclude(pk=self.instance.pk) if self.instance is not None else User.objects.all()
        if others.filter(Q(username__iexact=value) | Q(email__iexact=value)).exists():
            raise serializers.ValidationError("This username is already used by another account.")
        return value

    def validate_email(self, value: str) -> str:
        value = value.strip()
        qs = User.objects.filter(Q(email__iexact=value) | Q(username__iexact=value))
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if not value:
            raise serializers.ValidationError("Email is required.")
        if qs.exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    def validate(self, attrs):
        password = attrs.get("password")
        if self.instance is None and not password:
            raise serializers.ValidationError({"password": ["A password is required for new users."]})
        if password:
            candidate = self.instance or User(username=attrs.get("username", ""), email=attrs.get("email", ""))
            try:
                password_validation.validate_password(password, candidate)
            except DjangoValidationError as exc:
                raise serializers.ValidationError({"password": list(exc.messages)}) from exc
        request = self.context["request"]
        is_self = self.instance is not None and self.instance.pk == request.user.pk
        if is_self and (attrs.get("is_active") is False or attrs.get("is_system_admin") is False):
            raise serializers.ValidationError("You cannot deactivate or demote your own account.")
        return attrs

    FIELDS_AUDITED = ["username", "first_name", "last_name", "email", "is_active", "is_system_admin"]

    @transaction.atomic
    def create(self, validated):
        password = validated.pop("password")
        user = User(**validated)
        user.set_password(password)
        user.save()
        audit.record(
            actor=self.context["request"].user,
            action="user.created",
            entity=user,
            label=user.username,
            changes=audit.diff({}, audit.snapshot(user, self.FIELDS_AUDITED)),
        )
        return user

    @transaction.atomic
    def update(self, user, validated):
        before = audit.snapshot(user, self.FIELDS_AUDITED)
        password = validated.pop("password", None)
        for key, value in validated.items():
            setattr(user, key, value)
        if password:
            user.set_password(password)
        user.save()
        changes = audit.diff(before, audit.snapshot(user, self.FIELDS_AUDITED))
        if changes or password:
            audit.record(
                actor=self.context["request"].user,
                action="user.updated",
                entity=user,
                label=user.username,
                changes=changes,
                metadata={"password_reset": bool(password)},
            )
        request = self.context["request"]
        if password and user.pk == request.user.pk and hasattr(request, "session"):
            # A new password invalidates every session; keep the one that made the change.
            update_session_auth_hash(request, user)
        return user


class IsSystemAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.has_global_access)


class UserAdminViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """System administrators manage accounts. Users are deactivated, never deleted."""

    serializer_class = UserAdminSerializer
    permission_classes = [IsSystemAdmin]
    search_fields = ["username", "email", "first_name", "last_name"]
    ordering_fields = ["username", "date_joined", "last_login"]
    filterset_fields = ["is_active", "is_system_admin"]

    def get_queryset(self):
        return User.objects.prefetch_related(
            Prefetch("memberships", queryset=Membership.objects.select_related("department"))
        ).order_by("username")


class DirectoryViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """People in departments where the caller is staff or higher.

    Used to pick borrowers, assignees and custodians. Borrowers get an empty
    list (they never need to browse other people).
    """

    serializer_class = UserSummarySerializer
    search_fields = ["username", "email", "first_name", "last_name"]

    def get_queryset(self):
        qs = User.objects.filter(is_active=True)
        ids = access.department_ids(self.request.user, MembershipRole.STAFF)
        requested = query_id(self.request.query_params.get("department"))
        if requested is not None:
            # Narrow inside the caller's scope with a single join; never widen it.
            wanted = {requested}
            ids = wanted if ids is None else ids & wanted
        if ids is not None:
            qs = qs.filter(memberships__department_id__in=ids)
        return qs.distinct().order_by("username")


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfView(APIView):
    permission_classes = [permissions.AllowAny]

    @extend_schema(responses={204: None}, summary="Set the CSRF cookie")
    def get(self, request):
        return Response(status=status.HTTP_204_NO_CONTENT)


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(max_length=256, style={"input_type": "password"}, trim_whitespace=False)


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes: list = []
    throttle_classes = [LoginClientThrottle, LoginUsernameThrottle]
    throttle_scope = "login"

    @extend_schema(request=LoginSerializer, responses={200: MeSerializer}, summary="Log in with a session")
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(
            request,
            username=serializer.validated_data["username"],
            password=serializer.validated_data["password"],
        )
        if user is None or not user.is_active:
            audit.record(
                actor=None,
                action="auth.login_failed",
                entity_type="user",
                entity_id="-",
                metadata={"username": serializer.validated_data["username"][:150]},
            )
            return Response(
                {"detail": "Invalid username or password.", "code": "invalid_credentials"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        login(request, user)  # rotates the session key
        audit.record(actor=user, action="auth.login", entity=user, label=user.username)
        return Response(MeSerializer(user).data)


class LogoutView(APIView):
    @extend_schema(request=None, responses={204: None}, summary="Log out")
    def post(self, request):
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    @extend_schema(responses=MeSerializer, summary="Current user and memberships")
    def get(self, request):
        return Response(MeSerializer(request.user).data)


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(max_length=256, trim_whitespace=False)
    new_password = serializers.CharField(max_length=256, trim_whitespace=False)


class PasswordChangeView(APIView):
    # Keyed on the authenticated user, so colleagues behind one NAT don't share a bucket.
    throttle_classes = [PasswordChangeThrottle]

    @extend_schema(request=PasswordChangeSerializer, responses={204: None})
    def post(self, request):
        payload = PasswordChangeSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        current = payload.validated_data["current_password"]
        new = payload.validated_data["new_password"]
        if not request.user.check_password(current):
            raise serializers.ValidationError({"current_password": ["The current password is incorrect."]})
        try:
            password_validation.validate_password(new, request.user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"new_password": list(exc.messages)}) from exc
        request.user.set_password(new)
        request.user.save(update_fields=["password"])
        update_session_auth_hash(request, request.user)
        audit.record(
            actor=request.user, action="auth.password_changed", entity=request.user, label=request.user.username
        )
        return Response(status=status.HTTP_204_NO_CONTENT)
