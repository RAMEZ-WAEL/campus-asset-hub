from celery import shared_task

from . import services


@shared_task(max_retries=3, default_retry_delay=60)
def send_due_reminders() -> int:
    return services.send_due_reminders()


@shared_task(max_retries=3, default_retry_delay=60)
def process_overdue_loans() -> int:
    return services.process_overdue()
