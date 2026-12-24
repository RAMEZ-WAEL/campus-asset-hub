import django_filters
from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.api import UserSummarySerializer
from apps.assets.models import Asset
from apps.common.filters import FilterSet
from apps.organization import access
from apps.organization.models import MembershipRole

from . import services
from .models import Reservation, ReservationStatus


class AssetRefSerializer(serializers.ModelSerializer):
    department_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Asset
        fields = ["id", "inventory_tag", "name", "department_id"]


class ReservationSerializer(serializers.ModelSerializer):
    asset_detail = AssetRefSerializer(source="asset", read_only=True)
    requester = UserSummarySerializer(read_only=True)
    decided_by = UserSummarySerializer(read_only=True, allow_null=True)
    asset = serializers.PrimaryKeyRelatedField(queryset=Asset.objects.all())
    can_review = serializers.SerializerMethodField()
    can_cancel = serializers.SerializerMethodField()

    class Meta:
        model = Reservation
        fields = [
            "id",
            "asset",
            "asset_detail",
            "requester",
            "purpose",
            "starts_at",
            "ends_at",
            "status",
            "decided_by",
            "decided_at",
            "rejection_reason",
            "cancelled_at",
            "can_review",
            "can_cancel",
            "created_at",
        ]
        read_only_fields = [
            "status",
            "decided_by",
            "decided_at",
            "rejection_reason",
            "cancelled_at",
            "created_at",
        ]

    def validate_asset(self, asset):
        # Unknown and out-of-scope assets look the same: no existence leak.
        if not access.is_member(self.context["request"].user, asset.department_id):
            raise serializers.ValidationError("Asset not found.")
        return asset

    def get_can_review(self, r) -> bool:
        user = self.context["request"].user
        return (
            r.status == ReservationStatus.PENDING
            and access.has_role(user, r.asset.department_id, MembershipRole.STAFF)
            and (r.requester_id != user.id or user.has_global_access)
        )

    def get_can_cancel(self, r) -> bool:
        user = self.context["request"].user
        if r.status not in (ReservationStatus.PENDING, ReservationStatus.APPROVED):
            return False
        return r.requester_id == user.id or access.has_role(user, r.asset.department_id, MembershipRole.STAFF)

    def create(self, validated):
        return services.request_reservation(
            self.context["request"].user,
            validated["asset"],
            validated["starts_at"],
            validated["ends_at"],
            validated["purpose"],
        )


class ReservationFilter(FilterSet):
    status = django_filters.MultipleChoiceFilter(choices=ReservationStatus.choices)
    department = django_filters.NumberFilter(field_name="asset__department")
    mine = django_filters.BooleanFilter(method="filter_mine")
    starts_after = django_filters.IsoDateTimeFilter(field_name="starts_at", lookup_expr="gte")
    starts_before = django_filters.IsoDateTimeFilter(field_name="starts_at", lookup_expr="lt")

    class Meta:
        model = Reservation
        fields = ["asset", "requester"]

    def filter_mine(self, qs, name, value):
        user = self.request.user
        return qs.filter(requester=user) if value else qs.exclude(requester=user)


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500)


class ReservationViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet
):
    serializer_class = ReservationSerializer
    filterset_class = ReservationFilter
    search_fields = ["purpose", "asset__inventory_tag", "asset__name", "requester__username"]
    ordering_fields = ["starts_at", "created_at", "status"]
    ordering = ["-starts_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Reservation.objects.none()
        user = self.request.user
        qs = Reservation.objects.select_related("asset", "requester", "decided_by")
        staff_ids = access.department_ids(user, MembershipRole.STAFF)
        if staff_ids is None:
            return qs
        return qs.filter(Q(requester=user) | Q(asset__department_id__in=staff_ids))

    def _respond(self, reservation):
        return Response(self.get_serializer(self.get_queryset().get(pk=reservation.pk)).data)

    @extend_schema(request=None, responses=ReservationSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self._respond(services.approve(request.user, self.get_object()))

    @extend_schema(request=ReasonSerializer, responses=ReservationSerializer)
    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        payload = ReasonSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        return self._respond(services.reject(request.user, self.get_object(), payload.validated_data.get("reason", "")))

    @extend_schema(request=ReasonSerializer, responses=ReservationSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        payload = ReasonSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        return self._respond(services.cancel(request.user, self.get_object(), payload.validated_data.get("reason", "")))
