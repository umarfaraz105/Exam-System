"""Background job: bulk order generation (plan + render PDFs). Idempotent and retry-safe."""

from app.core.config import settings
from app.core.db import SessionLocal
from app.modules.orders import service
from app.worker import celery_app


@celery_app.task(
    name="orders.run_batch", autoretry_for=(Exception,), retry_backoff=True, max_retries=2
)  # type: ignore[untyped-decorator]
def run_batch_task(batch_id: int) -> int:
    with SessionLocal() as session:
        service.run_batch(session, batch_id)
    return batch_id


def enqueue(batch_id: int) -> None:
    if settings.run_jobs_inline:
        run_batch_task.apply(args=(batch_id,))
    else:
        run_batch_task.delay(batch_id)
