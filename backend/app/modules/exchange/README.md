# exchange module

Duty exchange (Phase 6): a faculty member hands a published duty to a colleague; the colleague accepts; the Principal
approves; the master roster is updated in one transaction.

- `service.py`: state machine, eligibility and availability checks (re-run at every step), atomic approval, roster patch, reminder move, notifications, audit.
- `router.py`: `/exchange/*` for faculty, `/admin/exchanges*` for the Principal dashboard.
- Rules and the decision record: `docs/WORKFLOWS.md` (Duty exchange), `docs/DECISIONS/0012-duty-exchange.md`.
