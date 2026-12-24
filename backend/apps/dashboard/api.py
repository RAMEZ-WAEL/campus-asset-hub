"""Dashboard metrics computed from live queries, scoped to the caller."""

from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.assets.models import Asset, AssetStatus
from apps.assets.services import with_availability
from apps.audit.api import AuditEventSerializer
from apps.audit.models import AuditEvent
from apps.common.params import query_id
from apps.loans.models import Loan, LoanStatus
from apps.maintenance.models import OPEN_STATUSES, MaintenanceTicket
from apps.organization import access
from apps.organization.models import MembershipRole
from apps.reservations.models import Reservation, ReservationStatus

SummarySerializer = inline_serializer(
    "DashboardSummary",
    {
        "scope": serializers.CharField(),
        "assets_total": serializers.IntegerField(),
        "assets_by_status": serializers.DictField(child=serializers.IntegerField()),
        "assets_available": serializers.IntegerField(),
        "loans_active": serializers.IntegerField(),
        "loans_overdue": serializers.IntegerField(),
        "loans_due_soon": serializers.IntegerField(),
        "reservations_pending": serializers.IntegerField(),
        "reservations_upcoming": serializers.IntegerField(),
        "maintenance_open": serializers.IntegerField(),
        "maintenance_by_priority": serializers.DictField(child=serializers.IntegerField()),
        "my_active_loans": serializers.IntegerField(),
        "my_upcoming_reservations": serializers.IntegerField(),
        "recent_activity": AuditEventSerializer(many=True),
    },
)


class DashboardView(APIView):
    @extend_schema(responses=SummarySerializer, summary="Dashboard metrics for the caller's departments")
    def get(self, request):
        user = request.user
        now = timezone.now()
        dept = query_id(request.query_params.get("department"))
        staff_ids = access.department_ids(user, MembershipRole.STAFF)
        manager_ids = access.department_ids(user, MembershipRole.MANAGER)

        def limit(qs, field):
            if staff_ids is not None:
                qs = qs.filter(**{f"{field}__in": staff_ids})
            if dept is not None:
                qs = qs.filter(**{field: dept})
            return qs

        assets = limit(Asset.objects.all(), "department_id")
        by_status = {s.value: 0 for s in AssetStatus}
        for row in assets.values("status").annotate(n=Count("id")):
            by_status[row["status"]] = row["n"]
        loans = limit(Loan.objects.filter(status=LoanStatus.ACTIVE), "asset__department_id")
        loan_counts = loans.aggregate(
            active=Count("id"),
            overdue=Count("id", filter=Q(due_at__lte=now)),
            due_soon=Count("id", filter=Q(due_at__gt=now, due_at__lte=now + timedelta(hours=48))),
        )
        reservations = limit(Reservation.objects.all(), "asset__department_id")
        res_counts = reservations.aggregate(
            pending=Count("id", filter=Q(status=ReservationStatus.PENDING, starts_at__gt=now)),
            upcoming=Count(
                "id",
                filter=Q(status=ReservationStatus.APPROVED, starts_at__gt=now, starts_at__lte=now + timedelta(days=7)),
            ),
        )
        tickets = limit(MaintenanceTicket.objects.filter(status__in=OPEN_STATUSES), "asset__department_id")
        by_priority = {row["priority"]: row["n"] for row in tickets.values("priority").annotate(n=Count("id"))}

        events = AuditEvent.objects.select_related("actor")
        if manager_ids is not None:
            events = events.filter(department_id__in=manager_ids)
        recent = events.order_by("-created_at")[:10] if manager_ids is None or manager_ids else []

        return Response(
            {
                "scope": "all" if staff_ids is None else ("departments" if staff_ids else "personal"),
                "assets_total": assets.count(),
                "assets_by_status": by_status,
                "assets_available": with_availability(assets).filter(is_available=True).count(),
                "loans_active": loan_counts["active"],
                "loans_overdue": loan_counts["overdue"],
                "loans_due_soon": loan_counts["due_soon"],
                "reservations_pending": res_counts["pending"],
                "reservations_upcoming": res_counts["upcoming"],
                "maintenance_open": sum(by_priority.values()),
                "maintenance_by_priority": by_priority,
                "my_active_loans": Loan.objects.filter(borrower=user, status=LoanStatus.ACTIVE).count(),
                "my_upcoming_reservations": Reservation.objects.filter(
                    requester=user, status__in=[ReservationStatus.PENDING, ReservationStatus.APPROVED], ends_at__gt=now
                ).count(),
                "recent_activity": AuditEventSerializer(recent, many=True).data,
            }
        )
