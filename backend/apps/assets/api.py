import django_filters
from django.db import transaction
from django.db.models import Case, CharField, F, Q, Value, When
from drf_spectacular.utils import OpenApiTypes, extend_schema, inline_serializer
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from apps.accounts.api import UserSummarySerializer
from apps.accounts.models import User
from apps.audit import service as audit
from apps.audit.api import AuditEventSerializer
from apps.audit.models import AuditEvent
from apps.common.filters import FilterSet
from apps.organization import access
from apps.organization.models import Department, MembershipRole

from . import services
from .models import Asset, AssetStatus, Category

HIDDEN_FROM_BORROWERS = ("purchase_cost", "purchase_date", "notes", "serial_number", "custodian")


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name", "description"]

    def validate_name(self, value: str) -> str:
        # Imports match category names without case, so "laptop" and "Laptop" cannot both exist.
        others = Category.objects.exclude(pk=self.instance.pk) if self.instance else Category.objects.all()
        if others.filter(name__iexact=value).exists():
            raise serializers.ValidationError("A category with this name already exists.")
        return value


class CanManageCategories(BasePermission):
    def has_permission(self, request, view):
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return True
        # Categories are shared by every department, so only system admins change them.
        return request.user.has_global_access


class CategoryViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    queryset = Category.objects.order_by("name")
    serializer_class = CategorySerializer
    permission_classes = [CanManageCategories]
    search_fields = ["name"]
    pagination_class = None
    FIELDS_AUDITED = ["name", "description"]

    @transaction.atomic
    def perform_create(self, serializer):
        category = serializer.save()
        audit.record(
            actor=self.request.user,
            action="category.created",
            entity=category,
            changes=audit.diff({}, audit.snapshot(category, self.FIELDS_AUDITED)),
        )

    @transaction.atomic
    def perform_update(self, serializer):
        before = audit.snapshot(serializer.instance, self.FIELDS_AUDITED)
        category = serializer.save()
        changes = audit.diff(before, audit.snapshot(category, self.FIELDS_AUDITED))
        if changes:
            audit.record(actor=self.request.user, action="category.updated", entity=category, changes=changes)


class DepartmentRefSerializer(serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = ["id", "code", "name"]


class AssetSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    department_detail = DepartmentRefSerializer(source="department", read_only=True)
    custodian_detail = UserSummarySerializer(source="custodian", read_only=True, allow_null=True)
    is_available = serializers.BooleanField(read_only=True)
    has_active_loan = serializers.BooleanField(read_only=True)
    can_manage = serializers.SerializerMethodField()

    category = serializers.PrimaryKeyRelatedField(queryset=Category.objects.all())
    department = serializers.PrimaryKeyRelatedField(queryset=Department.objects.filter(is_active=True))
    custodian = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True), allow_null=True, required=False
    )

    class Meta:
        model = Asset
        fields = [
            "id",
            "inventory_tag",
            "name",
            "description",
            "category",
            "category_name",
            "manufacturer",
            "model_number",
            "serial_number",
            "department",
            "department_detail",
            "building",
            "room",
            "purchase_date",
            "purchase_cost",
            "warranty_expires",
            "custodian",
            "custodian_detail",
            "status",
            "is_loanable",
            "is_available",
            "has_active_loan",
            "notes",
            "status_changed_at",
            "can_manage",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["status", "status_changed_at", "created_at", "updated_at"]

    def get_can_manage(self, asset) -> bool:
        return access.has_role(self.context["request"].user, asset.department_id, MembershipRole.STAFF)

    def validate_inventory_tag(self, value: str) -> str:
        value = value.strip().upper()
        if not value:
            raise serializers.ValidationError("Inventory tag is required.")
        # Checked again here because upper-casing can make a tag longer ("ß" becomes "SS").
        limit = Asset._meta.get_field("inventory_tag").max_length
        if len(value) > limit:
            raise serializers.ValidationError(f"Ensure this field has no more than {limit} characters.")
        return value

    def validate_serial_number(self, value: str) -> str:
        return value.strip()

    def validate(self, attrs):
        # A partial update may send only one of the two dates; compare it with the stored one.
        purchase = attrs.get("purchase_date", getattr(self.instance, "purchase_date", None))
        warranty = attrs.get("warranty_expires", getattr(self.instance, "warranty_expires", None))
        if purchase and warranty and warranty < purchase:
            raise serializers.ValidationError(
                {"warranty_expires": ["Warranty cannot expire before the purchase date."]}
            )
        return attrs

    def to_representation(self, asset):
        if not hasattr(asset, "is_available"):
            # Instances returned by services are not annotated.
            asset.has_active_loan = asset.loans.filter(status="active").exists()
            asset.is_available = services.is_available(asset)
        data = super().to_representation(asset)
        if not data.get("can_manage"):
            for field in HIDDEN_FROM_BORROWERS:
                data.pop(field, None)
            data.pop("custodian_detail", None)
        return data

    def create(self, validated):
        return services.create_asset(self.context["request"].user, validated)

    def update(self, asset, validated):
        return services.update_asset(self.context["request"].user, asset, validated)


class AssetFilter(FilterSet):
    available = django_filters.BooleanFilter(field_name="is_available")
    status = django_filters.MultipleChoiceFilter(choices=AssetStatus.choices)
    # Staff-only attributes: filtering on them is limited to departments where the
    # caller is staff, otherwise borrowers could recover hidden values by probing.
    custodian = django_filters.NumberFilter(method="filter_staff_only")
    warranty_expires_before = django_filters.DateFilter(method="filter_staff_only")

    class Meta:
        model = Asset
        fields = ["department", "category", "is_loanable", "building"]

    def filter_staff_only(self, qs, name, value):
        lookup = {"custodian": "custodian_id", "warranty_expires_before": "warranty_expires__lte"}[name]
        qs = qs.filter(**{lookup: value})
        staff_ids = access.department_ids(self.request.user, MembershipRole.STAFF)
        return qs if staff_ids is None else qs.filter(department_id__in=staff_ids)


class LifecycleSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=AssetStatus.choices)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500)


class AssetViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Inventory. Assets are retired/disposed through ``lifecycle``, never deleted."""

    serializer_class = AssetSerializer
    filterset_class = AssetFilter
    # ``staff_serial`` is the serial number only where the caller is staff (see get_queryset).
    search_fields = ["inventory_tag", "name", "staff_serial", "manufacturer", "model_number", "building", "room"]
    ordering_fields = ["inventory_tag", "name", "status", "created_at", "updated_at", "warranty_expires"]
    ordering = ["inventory_tag"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Asset.objects.none()
        user = self.request.user
        qs = services.with_availability(Asset.objects.select_related("category", "department", "custodian"))
        if user.has_global_access:
            return qs.annotate(staff_serial=F("serial_number"))
        staff_ids = access.department_ids(user, MembershipRole.STAFF) or set()
        qs = qs.annotate(
            staff_serial=Case(
                When(department_id__in=staff_ids, then=F("serial_number")), default=Value(""), output_field=CharField()
            )
        )
        member_ids = access.department_ids(user, MembershipRole.BORROWER) or set()
        # Borrowers only see equipment that is still part of the active fleet.
        return qs.filter(
            Q(department_id__in=staff_ids)
            | Q(department_id__in=member_ids, status__in=[AssetStatus.IN_SERVICE, AssetStatus.IN_MAINTENANCE])
        )

    @extend_schema(
        responses={(200, "text/csv"): OpenApiTypes.STR},
        summary="Export the filtered inventory as CSV (staff and above)",
    )
    @action(detail=False, methods=["get"], url_path="export")
    def export(self, request):
        from django.http import StreamingHttpResponse
        from django.utils import timezone

        from apps.transfers import csv_io

        staff_ids = access.department_ids(request.user, MembershipRole.STAFF)
        queryset = self.filter_queryset(self.get_queryset())
        if staff_ids is not None:
            if not staff_ids:
                raise PermissionDenied("Only staff can export inventory.")
            queryset = queryset.filter(department_id__in=staff_ids)
        response = StreamingHttpResponse(
            csv_io.stream_csv(csv_io.export_rows(queryset[:50000])), content_type="text/csv; charset=utf-8"
        )
        response["Content-Disposition"] = f'attachment; filename="assets-{timezone.now():%Y%m%d-%H%M}.csv"'
        audit.record(
            actor=request.user,
            action="asset.exported",
            entity_type="asset",
            entity_id="*",
            metadata={"filters": {k: v for k, v in request.query_params.items() if k != "page"}},
        )
        return response

    @extend_schema(
        request=LifecycleSerializer, responses=AssetSerializer, summary="Retire, dispose, reinstate or mark lost"
    )
    @action(detail=True, methods=["post"])
    def lifecycle(self, request, pk=None):
        asset = self.get_object()
        payload = LifecycleSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        services.change_status(
            request.user, asset, payload.validated_data["status"], payload.validated_data.get("reason", "")
        )
        return Response(self.get_serializer(self.get_queryset().get(pk=asset.pk)).data)

    @extend_schema(responses=AuditEventSerializer(many=True), summary="Audit history of the asset")
    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        asset = self.get_object()
        access.require_role(request.user, asset.department_id, MembershipRole.STAFF)

        def ids(qs):
            return [str(pk) for pk in qs.values_list("pk", flat=True)]

        events = access.scope(
            AuditEvent.objects.select_related("actor"), request.user, MembershipRole.STAFF, field="department_id"
        ).filter(
            Q(entity_type="asset", entity_id=str(asset.pk))
            | Q(entity_type="reservation", entity_id__in=ids(asset.reservations.all()))
            | Q(entity_type="loan", entity_id__in=ids(asset.loans.all()))
            | Q(entity_type="maintenanceticket", entity_id__in=ids(asset.maintenance_tickets.all()))
        )
        page = self.paginate_queryset(events)
        return self.get_paginated_response(AuditEventSerializer(page, many=True).data)

    @extend_schema(
        responses=inline_serializer(
            "AssetSchedule",
            {
                "busy": serializers.ListField(child=serializers.DictField()),
            },
        ),
        summary="Upcoming busy windows (active reservations and the current loan)",
    )
    @action(detail=True, methods=["get"])
    def schedule(self, request, pk=None):
        from django.utils import timezone

        from apps.loans.models import Loan, LoanStatus
        from apps.reservations.models import ACTIVE_STATUSES, Reservation

        asset = self.get_object()
        now = timezone.now()
        busy = [
            {"kind": "reservation", "status": r.status, "starts_at": r.starts_at, "ends_at": r.ends_at, "id": r.id}
            for r in Reservation.objects.filter(asset=asset, status__in=ACTIVE_STATUSES, ends_at__gt=now).order_by(
                "starts_at"
            )[:50]
        ]
        loan = Loan.objects.filter(asset=asset, status=LoanStatus.ACTIVE).first()
        if loan:
            busy.insert(
                0,
                {
                    "kind": "loan",
                    "status": "active",
                    "starts_at": loan.issued_at,
                    "ends_at": loan.due_at,
                    "id": loan.id,
                },
            )
        return Response({"busy": serializers.ListField(child=serializers.DictField()).to_representation(busy)})
