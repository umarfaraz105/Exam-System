# notifications module

Phase 7: reminders and delivery.

- `service.py`: reminder schedule (evening before + hours before, local time), `reconcile_reminders` (idempotent; runs
  after every timetable / roster change), send-time rendering with the current seat or duty location, the dispatcher
  (claim, multi-channel send, retry with backoff, dead letter), duty-reminder hand-over for exchanges, read models.
- `providers.py`: `MockProvider` (default), `EmailProvider` (SMTP with a recipient allowlist), `WebPushProvider`
  (pywebpush, VAPID). Selected by `NOTIFICATION_PROVIDER`.
- `tasks.py`: Celery tasks (dispatcher on the beat schedule; reconcile job). `runner.py`: local loop without Celery.
- `router.py`: `/me/notifications`, push subscriptions, `/admin/notifications` (delivery log, dispatch, retry, rebuild).

Details: `docs/NOTIFICATIONS.md`, decision record `docs/DECISIONS/0013-notification-delivery.md`.
