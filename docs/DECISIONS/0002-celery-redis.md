# ADR-0002 Celery + Redis for jobs
Context: OCR, solvers, PDFs, fan-out must be async, retryable. Decision: Celery with Redis broker, late acks, idempotency keys. Alternatives: APScheduler (no distributed workers). Consequences: extra services in compose.
