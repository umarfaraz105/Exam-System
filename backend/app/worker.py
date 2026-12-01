"""Celery app. Background jobs (OCR, solvers, PDFs, notifications) register here."""

from celery import Celery

from app.core.config import settings

celery_app = Celery("exam", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.imports = [
    "app.modules.registration.tasks",
    "app.modules.timetable.tasks",
    "app.modules.seating.tasks",
    "app.modules.duty.tasks",
    "app.modules.notifications.tasks",
    "app.modules.orders.tasks",
]
# Run the notification dispatcher every minute. Exactly ONE beat process may run (see docs/DEPLOYMENT.md);
# workers can be scaled freely because each message is claimed atomically before sending.
celery_app.conf.beat_schedule = {
    "dispatch-notifications": {"task": "notifications.dispatch_due", "schedule": 60.0},
}
celery_app.conf.timezone = "UTC"
celery_app.conf.task_acks_late = True
celery_app.conf.task_reject_on_worker_lost = True


@celery_app.task(name="system.ping")  # type: ignore[untyped-decorator]
def ping() -> str:
    return "pong"
