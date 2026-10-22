from django.conf import settings
from django.http import HttpResponse
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.accounts.api import UserSummarySerializer
from apps.organization import access
from apps.organization.models import Department, MembershipRole

from . import csv_io, services
from .models import ImportJob


class ImportJobSerializer(serializers.ModelSerializer):
    created_by = UserSummarySerializer(read_only=True)
    department_name = serializers.CharField(source="department.name", read_only=True)

    class Meta:
        model = ImportJob
        fields = [
            "id",
            "filename",
            "department",
            "department_name",
            "status",
            "total_rows",
            "created_count",
            "errors",
            "created_by",
            "created_at",
            "finished_at",
        ]
        read_only_fields = fields


class ImportUploadSerializer(serializers.Serializer):
    department = serializers.PrimaryKeyRelatedField(queryset=Department.objects.filter(is_active=True))
    file = serializers.FileField()


class ImportJobViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """CSV asset import. Managers only; imports are all-or-nothing."""

    serializer_class = ImportJobSerializer
    parser_classes = [MultiPartParser]
    filterset_fields = ["department", "status"]

    def get_queryset(self):
        qs = ImportJob.objects.select_related("created_by", "department").defer("payload")
        return access.scope(qs, self.request.user, MembershipRole.MANAGER)

    def get_throttles(self):
        if self.action == "create":
            self.throttle_scope = "import"
            return [ScopedRateThrottle()]
        return super().get_throttles()

    @extend_schema(request={"multipart/form-data": ImportUploadSerializer}, responses=ImportJobSerializer)
    def create(self, request):
        payload = ImportUploadSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        upload = payload.validated_data["file"]
        department = payload.validated_data["department"]
        access.require_role(request.user, department.id, MembershipRole.MANAGER)
        # Read at most one byte past the limit so oversized files are rejected
        # without buffering them entirely.
        raw = upload.read(settings.CAH_IMPORT_MAX_BYTES + 1)
        job = services.start_import(request.user, department, upload.name, raw)
        job.refresh_from_db()
        return Response(ImportJobSerializer(job).data, status=201)

    @extend_schema(responses={(200, "text/csv"): OpenApiTypes.STR}, summary="Download the CSV template")
    @action(detail=False, methods=["get"])
    def template(self, request):
        response = HttpResponse(csv_io.template_csv(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="asset-import-template.csv"'
        return response
