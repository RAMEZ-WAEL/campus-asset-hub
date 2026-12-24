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

UNFINISHED = (ImportStatus.QUEUED, ImportStatus.PROCESSING)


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

        def enqueue() -> None:
            try:
                run_import.delay(job.pk)
            except Exception:
                # Broker down: say so now instead of leaving the job "queued" for ever.
                logger.exception("Import %s could not be queued", job.pk)
                _fail(
                    job,
                    [
                        {
                            "row": None,
                            "column": None,
                            "message": "Large imports are not available right now. Please try again later.",
                        }
                    ],
                )

        transaction.on_commit(enqueue)
        return job
    return process_import(job.pk)


def process_import(job_id: int) -> ImportJob:
    """Idempotent: a job that already finished is returned unchanged.

    The queue can deliver a job twice (a worker is killed, a connection drops).
    The assets and the "succeeded" status are therefore committed together, with
    the job row locked: a second delivery either waits and finds a finished job,
    or finds nothing written and starts again.
    """
    jobs = ImportJob.objects
    started = jobs.filter(pk=job_id, status__in=UNFINISHED).update(status=ImportStatus.PROCESSING)
    if not started:
        return jobs.get(pk=job_id)
    try:
        with transaction.atomic():
            job = jobs.select_for_update().get(pk=job_id)
            if job.status not in UNFINISHED:
                return job
            result = csv_io.validate_rows(csv_io.read_rows(job.payload))
            if result.errors:
                return _fail(job, result.errors)
            created = csv_io.apply_import(job, result.rows)
            job.status = ImportStatus.SUCCEEDED
            job.created_count = created
            job.errors = []
            job.payload = ""
            job.finished_at = timezone.now()
            job.save(update_fields=["status", "created_count", "errors", "payload", "finished_at", "updated_at"])
            return job
    except IntegrityError:
        job = jobs.get(pk=job_id)
        # A concurrent import or edit claimed a tag/serial between validation and insert.
        logger.info("Import %s lost a uniqueness race", job.pk)
        return _fail(
            job,
            [{"row": None, "column": None, "message": "Another change created conflicting assets. Retry the import."}],
        )
