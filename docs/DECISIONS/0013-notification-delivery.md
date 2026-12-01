# ADR 0013: Notifications as a durable outbox with send-time rendering

## Context
Phase 7 must deliver reminders at fixed times without users opening the app, survive worker crashes and retries
without duplicates, follow postponements and duty exchanges, and swap mock for real channels by configuration.

## Decision
- **Outbox table.** Every message (event or reminder) is a `notification` row written in the same transaction as the
  event that causes it, with a unique idempotency key. A dispatcher sends due rows. Nothing is sent from inside a
  request.
- **Reminders are rows with a send time**, reconciled against the timetable and roster after every change. The key
  includes the send time, so a moved exam naturally produces new reminders and the old ones are cancelled.
- **Content is rendered at send time** from current data (seat, room, duty holder). A reminder that no longer applies is
  cancelled instead of sent. This removes a whole class of "stale content" bugs and covers seating confirmed after the
  reminders were scheduled.
- **Claim before send** (compare-and-set on status) and **per-channel delivery tracking** give effectively-once delivery
  per channel; stable Message-ID / push tag let receivers de-duplicate the remaining crash window.
- **Backoff and dead letter** after `notify.max_attempts`; permanent errors dead-letter immediately.
- **Celery beat every minute** triggers the dispatcher; the per-run batch size is the rate limit. A plain loop
  (`runner.py`) covers setups without Redis.

## Alternatives considered
- **One Celery task per reminder with an ETA.** Rejected: ETAs live in the broker, are lost or duplicated on broker
  restarts, are hard to cancel after a postponement, and invisible to admins.
- **Render content when scheduling.** Rejected: the seat is often not known yet, and any later change would need every
  reminder rewritten.
- **APScheduler in the API process.** Rejected: the API must stay stateless and horizontally scalable.

## Consequences
- The notification table grows by about two rows per student per exam; old SENT/CANCELLED rows can be archived after
  the exam cycle (not implemented yet).
- Exactly one beat must run; workers scale freely.
- A crash after a provider accepted a message but before the row was updated can re-send once on retry; receivers can
  de-duplicate with the stable id or tag.
