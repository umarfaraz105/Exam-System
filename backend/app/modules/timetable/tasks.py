"""Background job: build a timetable draft (solver or OCR). Idempotent and retry-safe."""

from app.core.config import settings
from app.core.db import SessionLocal
from app.modules.timetable import service
from app.worker import celery_app


@celery_app.task(
    name="timetable.run_draft", autoretry_for=(Exception,), retry_backoff=True, max_retries=2
)  # type: ignore[untyped-decorator]
def run_draft_task(draft_id: int) -> int:
    with SessionLocal() as session:
        service.run_draft_job(session, draft_id)
    return draft_id


def enqueue(draft_id: int) -> None:
    """Queue the job (or run inline when RUN_JOBS_INLINE=true, e.g. tests/dev without a worker)."""
    if settings.run_jobs_inline:
        run_draft_task.apply(args=(draft_id,))
    else:
        run_draft_task.delay(draft_id)
