from __future__ import annotations

import logging

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit import service as audit
from apps.organization import access
from apps.organization.models import MembershipRole

from . import csv_io
from .models import ImportJob, ImportStatus

logger = logging.getLogger(__name__)


def _fail(job: ImportJob, errors: list[dict]) -> ImportJob:
    job.status = ImportStatus.FAILED
    job.errors = errors[:500]
    job.payload = ""
    job.finished_at = timezone.now()
    job.save(update_fields=["status", "errors", "payload", "finished_at", "updated_at"])
    audit.record(
        actor=job.created_by,
        action="import.failed",
        entity=job,
        label=job.filename,
        department_id=job.department_id,
        metadata={"errors": len(errors)},
    )
    return job


def start_import(actor, department, filename: str, raw: bytes) -> ImportJob:
    """Validate the file envelope, then process inline or hand off to Celery."""
    access.require_role(actor, department.id, MembershipRole.MANAGER)
    safe_name = (filename or "upload.csv").replace("/", "_").replace("\\", "_")[:200]
    job = ImportJob.objects.create(created_by=actor, department=department, filename=safe_name)
    try:
        text = csv_io.decode(raw)
        rows = csv_io.read_rows(text)
    except csv_io.ImportFileError as exc:
        return _fail(job, [{"row": None, "column": None, "message": str(exc)}])

    job.total_rows = len(rows)
    job.payload = text
    job.save(update_fields=["total_rows", "payload", "updated_at"])
    if len(rows) > settings.CAH_IMPORT_ASYNC_THRESHOLD:
        from .tasks import run_import

        transaction.on_commit(lambda: run_import.delay(job.pk))
        return job
    return process_import(job.pk)


def process_import(job_id: int) -> ImportJob:
    """Idempotent: a job that already finished is returned unchanged."""
    with transaction.atomic():
        job = ImportJob.objects.select_for_update().get(pk=job_id)
        if job.status in (ImportStatus.SUCCEEDED, ImportStatus.FAILED):
            return job
        job.status = ImportStatus.PROCESSING
        job.save(update_fields=["status", "updated_at"])

    rows = csv_io.read_rows(job.payload)
    result = csv_io.validate_rows(rows)
    if result.errors:
        return _fail(job, result.errors)
    try:
        created = csv_io.apply_import(job, result.rows)
    except IntegrityError:
        # A concurrent import or edit claimed a tag/serial between validation and insert.
        logger.info("Import %s lost a uniqueness race", job.pk)
        return _fail(
            job,
            [{"row": None, "column": None, "message": "Another change created conflicting assets. Retry the import."}],
        )
    job.status = ImportStatus.SUCCEEDED
    job.created_count = created
    job.errors = []
    job.payload = ""
    job.finished_at = timezone.now()
    job.save(update_fields=["status", "created_count", "errors", "payload", "finished_at", "updated_at"])
    return job
