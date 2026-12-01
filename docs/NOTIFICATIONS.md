# Notifications

Automated delivery in the background: users do not need to open the app. Default channel is **mock** (nothing leaves the
server; the admin **Notifications** screen is the dev inbox). Real channels are switched on by configuration only.

## What is sent
| Event | Who | Type | When |
|---|---|---|---|
| Exam reminder (evening before) | every registered student of the exam | `EXAM_REMINDER` | 18:00 local the day before (`notify.reminder_evening_hour`) |
| Exam reminder (hours before) | same | `EXAM_REMINDER` | 2 hours before the start (`notify.reminder_hours_before`) |
| Duty reminders (same two times) | the faculty member holding the duty | `DUTY_REMINDER` | as above, using the session's start time |
| Timetable published | registered students | `TIMETABLE_PUBLISHED` | immediately |
| Exam rescheduled (postponement / emergency holiday) | students of the exam | `EXAM_RESCHEDULED` | immediately |
| Duty exchange steps | requester, peer, Principal | `exchange.*` | immediately |
| Registration upload reminder | the department's HOD | `registration.reminder` | immediately (admin "Remind") |
| Formal order issued / withdrawn | the faculty member | `ORDER_ISSUED` / `ORDER_WITHDRAWN` | immediately (on issue, or when a regenerated order no longer applies) |

Message content (built at send time, so it is always current):
- **Students:** course name and code, date, start–end time and session, block, room, building, row and seat (or "seat not allocated yet").
- **Faculty:** duty type, date and session with start time, block, room and building (or the scope, e.g. "Blocks 1-5", for relievers and the squad).

Times are computed in `TIMEZONE` (default `Asia/Kolkata`) and stored in UTC.

## Keeping reminders correct
`reconcile_reminders(year)` makes the stored reminders match the current timetable and roster: it creates missing ones,
cancels ones whose exam or duty moved or disappeared, and reactivates a cancelled one that applies again. It runs as a job
after: timetable publish, postponement, emergency holiday, roster publish, roster clear. It is idempotent (unique
`idempotency_key` per reminder, which includes the send time).

- **Postponement / holiday:** reminders at the old times are cancelled and new ones created at the new times.
- **Duty exchange:** on Principal approval the original holder's open reminders for that duty are cancelled and the same
  reminders are created (or reactivated) for the new holder, in the approval transaction.
- **Second line of defence:** when a reminder is about to be sent, the dispatcher re-checks that the exam is still at that
  time and that the duty still belongs to the recipient. If not, the reminder is cancelled, not sent.
- Reminders whose time has already passed when they are scheduled are not created.

## Delivery
```
Notification row: PENDING --claim--> SENDING --all channels ok--> SENT
                                        |--transient failure--> RETRY (backoff 60s, 120s, 240s, ...) --> ... --> DEAD
                                        |--permanent failure--> DEAD
                                        '--no longer applies--> CANCELLED
```
- The dispatcher runs every minute (Celery beat) and sends up to `notify.batch_size` (default 2000) messages per run;
  that is the rate limit.
- **No duplicates:** each message is claimed with a compare-and-set (`PENDING/RETRY -> SENDING`) before sending, so two
  workers never send the same message. Channels that already delivered are recorded in `delivered_via`, so a retry only
  re-tries the channels that failed. Email uses a stable `Message-ID` and push uses a stable `tag`, so a receiver can
  de-duplicate even after a crash between sending and recording.
- **Dead letters:** after `notify.max_attempts` (default 5) or a permanent error, the message is DEAD. Admins see it on the
  Notifications screen with its last error and can **Retry** it.
- A message stuck in SENDING for 10 minutes (worker died mid-send) is released for retry.

## Channels (`NOTIFICATION_PROVIDER`, comma separated)
| Name | What it does | Needs |
|---|---|---|
| `mock` (default) | records the message in the database only; the Notifications screen shows it | nothing |
| `email` | SMTP; recipients outside `EMAIL_RECIPIENT_ALLOWLIST` are skipped | `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM` (optional user/password/STARTTLS) |
| `webpush` | browser push via the service worker `public/sw.js`, even with no tab open | `pip install '.[push]'`, `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, HTTPS (or localhost) |

**Mock-mail policy:** do not point SMTP at the institutional server during development. The allowlist default only
accepts `@demo.edu` and `@example.com/.org` addresses, so dummy data cannot reach real people even if the SMTP settings
are wrong. Use a local catcher such as MailHog or `python -m aiosmtpd -n -l localhost:1025` to see emails.

Switching channels needs no code change: set `NOTIFICATION_PROVIDER=mock,webpush` (for example) and restart.

### Web Push setup
1. `pip install '.[push]'` (the Docker image includes it).
2. `vapid --gen` then `vapid --applicationServerKey`; put the private key and the application server key in `.env`.
3. `NOTIFICATION_PROVIDER=mock,webpush`, restart API and worker.
4. Users click **Turn on push notifications** in their portal. Expired subscriptions are removed automatically.

## Running the dispatcher
- **Docker:** the `beat` service triggers it every minute; `worker` runs it. Scale `worker`, never `beat` (see DEPLOYMENT.md).
- **Without Docker / Redis** (e.g. Windows + SQLite): run `python -m app.modules.notifications.runner` in a second terminal
  (every 60 s), or `--once` for one batch. The admin screen's **Send due now** button does the same once.

## Payloads
Reminder payload: `{academic_year, exam_id | duty_id, kind: "eve" | "pre", at}`; after sending, `message: {title, body}`
is stored so the user's list shows exactly what was sent. Event payloads are listed in `notification_text()`
(`notifications/service.py`).

## Wording of times (Phase 10D)
Reminder and event texts show 12-hour times and AM/PM sessions through `app/core/timefmt.py`: exam reminder `Mon 02 Nov 2026, 9:30 AM – 12:30 PM (AM session)`, duty reminder `... Mon 02 Nov 2026 AM session (starts 9:30 AM)`, exchange texts `... on 2026-11-02 AM`, "exam rescheduled" `Moved to 2026-11-05 PM session`. Reminders are rendered when they are sent, so queued reminders use the new wording. Texts already stored in a notification's payload (for example an exchange message created earlier) keep the words they were created with; nothing is migrated.

**De-duplication never depends on displayed text.** `idempotency_key` is built from ids, the reminder kind, the send time (`%Y%m%dT%H%M`) and the user id (`rem:{year}:{exam|duty}:{id}:{eve|pre}:{time}:{user}`, `exchange:{id}:{event}:{user}`, `exam-moved:{id}:{date}:{MORNING|AFTERNOON}`), never on 12-hour text, `AM`/`PM` or a session label. A test makes the display helpers raise while reminders are reconciled and checks that no key changes.
