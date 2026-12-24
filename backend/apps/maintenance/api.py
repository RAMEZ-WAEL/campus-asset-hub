import django_filters
from django.db.models import Case, IntegerField, Q, Value, When
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.response import Response

from apps.accounts.api import UserSummarySerializer
from apps.accounts.models import User
from apps.assets.models import Asset
from apps.common.filters import FilterBackend, FilterSet
from apps.organization import access
from apps.organization.models import MembershipRole
from apps.reservations.api import AssetRefSerializer

from . import services
from .models import OPEN_STATUSES, MaintenancePriority, MaintenanceStatus, MaintenanceStatusChange, MaintenanceTicket


class StatusChangeSerializer(serializers.ModelSerializer):
    actor = UserSummarySerializer(read_only=True)

    class Meta:
        model = MaintenanceStatusChange
        fields = ["id", "from_status", "to_status", "actor", "note", "created_at"]


class TicketSerializer(serializers.ModelSerializer):
    asset = serializers.PrimaryKeyRelatedField(queryset=Asset.objects.all())
    assignee = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True), required=False, allow_null=True
    )
    asset_detail = AssetRefSerializer(source="asset", read_only=True)
    reporter = UserSummarySerializer(read_only=True)
    assignee_detail = UserSummarySerializer(source="assignee", read_only=True, allow_null=True)
    history = StatusChangeSerializer(many=True, read_only=True)
    can_manage = serializers.SerializerMethodField()

    class Meta:
        model = MaintenanceTicket
        fields = [
            "id",
            "asset",
            "asset_detail",
            "title",
            "description",
            "priority",
            "status",
            "takes_asset_out_of_service",
            "reporter",
            "assignee",
            "assignee_detail",
            "cost",
            "resolution_notes",
            "started_at",
            "closed_at",
            "created_at",
            "updated_at",
            "history",
            "can_manage",
        ]
        read_only_fields = [
            "status",
            "reporter",
            "resolution_notes",
            "started_at",
            "closed_at",
            "created_at",
            "updated_at",
        ]

    def validate_asset(self, asset):
        if not access.is_member(self.context["request"].user, asset.department_id):
            raise serializers.ValidationError("Asset not found.")
        return asset

    def validate_cost(self, value):
        if value is not None and value < 0:
            raise serializers.ValidationError("Cost cannot be negative.")
        return value

    def to_representation(self, ticket):
        data = super().to_representation(ticket)
        if not data.get("can_manage"):
            # Reporters see progress, not internal costs or staff notes.
            data["cost"] = None
            data["resolution_notes"] = ""
            for entry in data.get("history", []):
                entry["note"] = ""
        return data

    def get_can_manage(self, ticket) -> bool:
        return access.has_role(self.context["request"].user, ticket.asset.department_id, MembershipRole.STAFF)

    def create(self, validated):
        return services.open_ticket(
            self.context["request"].user,
            validated["asset"],
            title=validated["title"],
            description=validated.get("description", ""),
            priority=validated.get("priority", MaintenancePriority.MEDIUM),
            takes_asset_out_of_service=validated.get("takes_asset_out_of_service", True),
            assignee=validated.get("assignee"),
        )

    def update(self, ticket, validated):
        validated.pop("asset", None)
        validated.pop("takes_asset_out_of_service", None)
        return services.update_ticket(self.context["request"].user, ticket, validated)


class TransitionSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=MaintenanceStatus.choices)
    note = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    resolution_notes = serializers.CharField(required=False, allow_blank=True, max_length=4000)
    cost = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True, min_value=0)


class TicketFilter(FilterSet):
    status = django_filters.MultipleChoiceFilter(choices=MaintenanceStatus.choices)
    priority = django_filters.MultipleChoiceFilter(choices=MaintenancePriority.choices)
    is_open = django_filters.BooleanFilter(method="filter_open")
    department = django_filters.NumberFilter(field_name="asset__department")

    class Meta:
        model = MaintenanceTicket
        fields = ["asset", "assignee", "reporter"]

    def filter_open(self, qs, name, value):
        return qs.filter(status__in=OPEN_STATUSES) if value else qs.exclude(status__in=OPEN_STATUSES)


class SeverityOrderingFilter(OrderingFilter):
    """``ordering=priority`` means severity; the stored words would sort alphabetically."""

    def filter_queryset(self, request, queryset, view):
        ordering = self.get_ordering(request, queryset, view) or ()
        if any(term.lstrip("-") == "priority" for term in ordering):
            rank = [When(priority=value, then=Value(i)) for i, value in enumerate(MaintenancePriority.values)]
            queryset = queryset.annotate(severity=Case(*rank, output_field=IntegerField()))
            ordering = [term.replace("priority", "severity") for term in ordering]
        return queryset.order_by(*ordering) if ordering else queryset


class TicketViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = TicketSerializer
    filterset_class = TicketFilter
    search_fields = ["title", "description", "asset__inventory_tag", "asset__name"]
    filter_backends = [FilterBackend, SearchFilter, SeverityOrderingFilter]
    ordering_fields = ["created_at", "priority", "status", "updated_at"]
    ordering = ["-created_at"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MaintenanceTicket.objects.none()
        user = self.request.user
        qs = MaintenanceTicket.objects.select_related("asset", "reporter", "assignee").prefetch_related(
            "history__actor"
        )
        staff_ids = access.department_ids(user, MembershipRole.STAFF)
        if staff_ids is None:
            return qs
        return qs.filter(Q(reporter=user) | Q(asset__department_id__in=staff_ids))

    @extend_schema(
        request=TransitionSerializer, responses=TicketSerializer, summary="Move the ticket through its workflow"
    )
    @action(detail=True, methods=["post"])
    def transition(self, request, pk=None):
        payload = TransitionSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        ticket = services.transition(
            request.user,
            self.get_object(),
            data["status"],
            note=data.get("note", ""),
            resolution_notes=data.get("resolution_notes", ""),
            cost=data.get("cost"),
        )
        return Response(self.get_serializer(self.get_queryset().get(pk=ticket.pk)).data)
