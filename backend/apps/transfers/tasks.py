from celery import shared_task

from . import services


@shared_task(bind=True, max_retries=3, default_retry_delay=30, acks_late=True)
def run_import(self, job_id: int) -> str:
    job = services.process_import(job_id)
    return job.status
