"""Duty background job (Celery). Idempotent and retry-safe."""

from app.core.config import settings
from app.core.db import SessionLocal
from app.modules.duty import service
from app.worker import celery_app


@celery_app.task(
    name="duty.run_plan", autoretry_for=(Exception,), retry_backoff=True, max_retries=2
)  # type: ignore[untyped-decorator]
def run_plan_task(plan_id: int) -> int:
    with SessionLocal() as s:
        service.run_plan_job(s, plan_id)
    return plan_id


def enqueue_plan(plan_id: int) -> None:
    if settings.run_jobs_inline:
        run_plan_task.apply(args=(plan_id,))
    else:
        run_plan_task.delay(plan_id)
