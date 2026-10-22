import django_filters
from rest_framework import mixins, serializers, viewsets

from apps.common.filters import FilterSet
from apps.organization import access
from apps.organization.models import MembershipRole

from .models import AuditEvent


class AuditEventSerializer(serializers.ModelSerializer):
    actor_name = serializers.SerializerMethodField()

    class Meta:
        model = AuditEvent
        fields = [
            "id",
            "action",
            "entity_type",
            "entity_id",
            "entity_label",
            "department_id",
            "actor",
            "actor_name",
            "changes",
            "metadata",
            "created_at",
        ]
        read_only_fields = fields

    def get_actor_name(self, event) -> str:
        return event.actor.display_name if event.actor else "System"


class AuditFilter(FilterSet):
    since = django_filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="gte")
    until = django_filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="lt")
    action_prefix = django_filters.CharFilter(field_name="action", lookup_expr="startswith")

    class Meta:
        model = AuditEvent
        fields = ["action", "entity_type", "entity_id", "actor", "department_id"]


class AuditEventViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Read-only. Managers see their departments' events; system admins see all.

    Events without a department (logins, user administration) are visible only
    to system administrators.
    """

    serializer_class = AuditEventSerializer
    filterset_class = AuditFilter
    search_fields = ["entity_label", "action"]
    ordering_fields = ["created_at"]

    def get_queryset(self):
        qs = AuditEvent.objects.select_related("actor")
        ids = access.department_ids(self.request.user, MembershipRole.MANAGER)
        if ids is None:
            return qs
        return qs.filter(department_id__in=ids)
