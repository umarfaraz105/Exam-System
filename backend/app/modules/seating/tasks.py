"""Seating background jobs (Celery). Idempotent and retry-safe."""

from datetime import date

from app.core.config import settings
from app.core.db import SessionLocal
from app.models import Shift
from app.modules.seating import service
from app.worker import celery_app


@celery_app.task(
    name="seating.run_plan", autoretry_for=(Exception,), retry_backoff=True, max_retries=2
)  # type: ignore[untyped-decorator]
def run_plan_task(plan_id: int) -> int:
    with SessionLocal() as s:
        service.run_plan_job(s, plan_id)
    return plan_id


@celery_app.task(
    name="seating.render_pdf", autoretry_for=(Exception,), retry_backoff=True, max_retries=2
)  # type: ignore[untyped-decorator]
def render_pdf_task(plan_id: int, day: str, shift: str) -> int:
    with SessionLocal() as s:
        service.pdf_job(s, plan_id, date.fromisoformat(day), Shift(shift))
    return plan_id


def enqueue_plan(plan_id: int) -> None:
    if settings.run_jobs_inline:
        run_plan_task.apply(args=(plan_id,))
    else:
        run_plan_task.delay(plan_id)


def enqueue_pdf(plan_id: int, day: date, shift: Shift) -> None:
    if settings.run_jobs_inline:
        render_pdf_task.apply(args=(plan_id, day.isoformat(), shift.value))
    else:
        render_pdf_task.delay(plan_id, day.isoformat(), shift.value)
