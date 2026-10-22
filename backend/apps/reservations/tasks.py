from celery import shared_task

from . import services


@shared_task(max_retries=3, default_retry_delay=60)
def expire_stale_reservations() -> int:
    return services.expire_stale()
