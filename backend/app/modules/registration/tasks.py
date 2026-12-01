"""Background job: parse large registration files. Idempotent (re-parse recomputes the preview)."""

from app.core.db import SessionLocal
from app.modules.registration import service
from app.worker import celery_app


@celery_app.task(
    name="registration.process_upload",
    autoretry_for=(Exception,),
    retry_backoff=True,  # type: ignore[untyped-decorator]
    max_retries=3,
)
def process_upload_task(upload_id: int) -> int:
    with SessionLocal() as session:
        service.process_upload(session, upload_id)
    return upload_id


def enqueue(upload_id: int) -> None:
    """Indirection so tests can stub the broker."""
    process_upload_task.delay(upload_id)
