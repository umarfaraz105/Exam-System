"""Local dispatcher loop for runs without Celery/Redis (e.g. Windows + SQLite):

    python -m app.modules.notifications.runner            # every 60 s until Ctrl+C
    python -m app.modules.notifications.runner --once     # one batch, then exit

In Docker / production the Celery beat schedule does this instead; do not run both.
"""

import argparse
import time

from app.modules.notifications.tasks import dispatch_due_task


def main() -> None:
    ap = argparse.ArgumentParser(description="Send due notifications")
    ap.add_argument("--once", action="store_true", help="run one batch and exit")
    ap.add_argument("--interval", type=int, default=60, help="seconds between runs (default 60)")
    args = ap.parse_args()
    while True:
        stats = dispatch_due_task.apply().get()
        if stats:
            print(stats, flush=True)
        if args.once:
            return
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
