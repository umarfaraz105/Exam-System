"""Background jobs: the dispatcher (every minute, via Celery beat) and reminder reconciliation (after publish /
reschedule / roster changes). Both are idempotent and safe to retry."""

from sqlalchemy import select

from app.core.config import settings
from app.core.db import SessionLocal
from app.models import Institution
from app.modules.notifications import service
from app.worker import celery_app


@celery_app.task(name="notifications.dispatch_due")  # type: ignore[untyped-decorator]
def dispatch_due_task() -> dict[str, int]:
    """Send everything due, for every institution. Runs from the beat schedule; no browser or user needed."""
    total: dict[str, int] = {}
    with SessionLocal() as session:
        for inst in session.scalars(select(Institution.id)):
            for k, v in service.dispatch_due(session, inst).items():
                total[k] = total.get(k, 0) + v
    return total


@celery_app.task(
    name="notifications.reconcile", autoretry_for=(Exception,), retry_backoff=True, max_retries=3
)  # type: ignore[untyped-decorator]
def reconcile_task(inst: int, year: str) -> dict[str, int]:
    with SessionLocal() as session:
        return service.reconcile_reminders(session, inst, year)


def enqueue_reconcile(inst: int, year: str) -> None:
    """Rebuild reminders for a year after the timetable or roster changed (inline when RUN_JOBS_INLINE=true)."""
    if settings.run_jobs_inline:
        reconcile_task.apply(args=(inst, year))
    else:
        reconcile_task.delay(inst, year)
