import django_filters
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.api import UserSummarySerializer
from apps.accounts.models import User
from apps.assets.models import Asset
from apps.common.filters import FilterSet
from apps.organization import access
from apps.organization.models import MembershipRole
from apps.reservations.api import AssetRefSerializer
from apps.reservations.models import Reservation

from . import services
from .models import Condition, Loan, LoanStatus


class LoanSerializer(serializers.ModelSerializer):
    asset = serializers.PrimaryKeyRelatedField(queryset=Asset.objects.all())
    borrower = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(is_active=True))
    reservation = serializers.IntegerField(required=False, allow_null=True, write_only=True)
    asset_detail = AssetRefSerializer(source="asset", read_only=True)
    borrower_detail = UserSummarySerializer(source="borrower", read_only=True)
    issued_by = UserSummarySerializer(read_only=True)
    closed_by = UserSummarySerializer(read_only=True, allow_null=True)
    is_overdue = serializers.SerializerMethodField()
    can_manage = serializers.SerializerMethodField()

    class Meta:
        model = Loan
        fields = [
            "id",
            "asset",
            "asset_detail",
            "borrower",
            "borrower_detail",
            "issued_by",
            "reservation",
            "status",
            "is_overdue",
            "issued_at",
            "due_at",
            "checkout_condition",
            "checkout_notes",
            "closed_at",
            "closed_by",
            "return_condition",
            "return_notes",
            "can_manage",
        ]
        # The service checks "one active loan per asset" under a row lock and answers 409 `already_loaned`.
        # DRF 3.18 would derive a validator from the same constraint and answer 400 before it runs.
        validators = []
        read_only_fields = ["status", "issued_at", "closed_at", "return_condition", "return_notes"]

    def validate_asset(self, asset):
        if not access.has_role(self.context["request"].user, asset.department_id, MembershipRole.BORROWER):
            raise serializers.ValidationError("Asset not found.")
        return asset

    def validate_reservation(self, value):
        if value is None:
            return None
        reservation = Reservation.objects.filter(pk=value).first()
        if reservation is None:
            # Same message as a reservation for another asset/borrower (no existence oracle).
            raise serializers.ValidationError("The reservation does not match this asset and borrower.")
        return reservation

    def to_representation(self, loan):
        data = super().to_representation(loan)
        data["reservation"] = loan.reservation_id
        return data

    def get_is_overdue(self, loan) -> bool:
        return loan.status == LoanStatus.ACTIVE and loan.due_at <= timezone.now()

    def get_can_manage(self, loan) -> bool:
        return access.has_role(self.context["request"].user, loan.asset.department_id, MembershipRole.STAFF)

    def create(self, validated):
        return services.issue_loan(
            self.context["request"].user,
            validated["asset"],
            validated["borrower"],
            validated["due_at"],
            validated.get("checkout_condition", Condition.GOOD),
            validated.get("checkout_notes", ""),
            validated.get("reservation"),
        )


class ReturnSerializer(serializers.Serializer):
    return_condition = serializers.ChoiceField(choices=Condition.choices)
    return_notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class ExtendSerializer(serializers.Serializer):
    due_at = serializers.DateTimeField()
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500)


class LostSerializer(serializers.Serializer):
    notes = serializers.CharField(max_length=2000)


class LoanFilter(FilterSet):
    status = django_filters.MultipleChoiceFilter(choices=LoanStatus.choices)
    overdue = django_filters.BooleanFilter(method="filter_overdue")
    department = django_filters.NumberFilter(field_name="asset__department")
    mine = django_filters.BooleanFilter(method="filter_mine")

    class Meta:
        model = Loan
        fields = ["asset", "borrower"]

    def filter_overdue(self, qs, name, value):
        overdue = Q(status=LoanStatus.ACTIVE, due_at__lte=timezone.now())
        return qs.filter(overdue) if value else qs.exclude(overdue)

    def filter_mine(self, qs, name, value):
        return qs.filter(borrower=self.request.user) if value else qs.exclude(borrower=self.request.user)


class LoanViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    serializer_class = LoanSerializer
    filterset_class = LoanFilter
    search_fields = ["asset__inventory_tag", "asset__name", "borrower__username", "borrower__email"]
    ordering_fields = ["issued_at", "due_at", "closed_at"]
    ordering = ["-issued_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Loan.objects.none()
        user = self.request.user
        qs = Loan.objects.select_related("asset", "borrower", "issued_by", "closed_by")
        staff_ids = access.department_ids(user, MembershipRole.STAFF)
        if staff_ids is None:
            return qs
        return qs.filter(Q(borrower=user) | Q(asset__department_id__in=staff_ids))

    def _respond(self, loan):
        return Response(self.get_serializer(self.get_queryset().get(pk=loan.pk)).data)

    @extend_schema(request=ReturnSerializer, responses=LoanSerializer, summary="Check the asset back in")
    @action(detail=True, methods=["post"], url_path="return")
    def return_(self, request, pk=None):
        payload = ReturnSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        loan = services.return_loan(
            request.user,
            self.get_object(),
            payload.validated_data["return_condition"],
            payload.validated_data.get("return_notes", ""),
        )
        return self._respond(loan)

    @extend_schema(request=ExtendSerializer, responses=LoanSerializer, summary="Extend the due date")
    @action(detail=True, methods=["post"])
    def extend(self, request, pk=None):
        payload = ExtendSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        loan = services.extend_loan(
            request.user, self.get_object(), payload.validated_data["due_at"], payload.validated_data.get("reason", "")
        )
        return self._respond(loan)

    @extend_schema(request=LostSerializer, responses=LoanSerializer, summary="Close the loan as lost (managers)")
    @action(detail=True, methods=["post"], url_path="mark-lost")
    def mark_lost(self, request, pk=None):
        payload = LostSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        return self._respond(services.mark_lost(request.user, self.get_object(), payload.validated_data["notes"]))
