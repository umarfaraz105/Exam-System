# Security

## Summary
| Area | Control | Where | Tested by |
|---|---|---|---|
| Authentication | JWT (HS256), expiry `JWT_EXPIRE_MINUTES` (default 480). Secret only from the environment. | `core/security.py` | `test_rbac_audit_seed.py` |
| Passwords | PBKDF2-SHA256, 200,000 iterations, per-user random salt, constant-time compare | `core/security.py` | `test_portals_workflow.py` |
| Brute force | Account lockout: 5 consecutive failures lock the account for 15 minutes (stored in the database) | `auth/router.py` | `test_portals_workflow.py` |
| Brute force, network | Per-IP rate limit (Redis): login 10/min, other API calls 600/min. Off by default; enable with `RATE_LIMIT_ENABLED=true`. Fails open if Redis is down. | `core/ratelimit.py` | `test_hardening.py` |
| Authorisation | RBAC: permission matrix, deny by default; every endpoint depends on `get_current_user` or `require_perm` | `auth/permissions.py`, `auth/deps.py` | `test_hardening.py::test_every_api_route_requires_authentication_unless_public` (automated walk of all 121 API endpoints), `test_rbac_audit_seed.py` |
| Tenant isolation | Every core table has `institution_id`; queries filter on the caller's institution | all modules | per-module tests |
| Audit | Every admin write records who, what, when and before/after in the same transaction; the audit trail can be exported | `audit/service.py`, `reports/service.py::audit_csv` | `test_hardening.py` |
| Files | Storage keys must stay inside the storage root (no `..`); order templates cannot read files or URLs | `core/storage.py`, `core/html_pdf.py`, `orders/templates.py` | `test_orders.py` (sandbox, no-file-read tests) |
| Templates | Admin-uploaded Jinja2 is rendered in a sandbox; output is HTML-escaped | `orders/templates.py` | `test_orders.py` |
| Errors | Unhandled errors return a generic JSON message with a request reference; details only in the server log | `main.py` | `test_errors.py` |
| Observability | `/metrics` (restrict at the load balancer), request IDs in logs, optional Sentry | `core/metrics.py` | `test_hardening.py` |
| Mail | No real institutional mail server is connected by default. Email only goes to allowlisted addresses. | `notifications/providers.py` | `test_notifications.py` |
| Secrets | Only from environment variables; `.env` is git-ignored; `.env.example` has placeholders | repo | manual |

## Threats considered
- **Credential stuffing / guessing:** lockout per account plus per-IP rate limiting. Note the limit is per IP; a botnet can still spread attempts. Lockout is the account-level control.
- **Privilege escalation:** the portal check at login is a convenience only; the real control is `require_perm` on every endpoint. Exchange final approval additionally requires the Principal flag in the service layer.
- **Students reading others' data:** student endpoints use the token's USN; there is no USN parameter to change.
- **Malicious admin template:** sandboxed Jinja2, no filesystem or network access, validated on upload, changes audited.
- **Notification abuse:** the email channel refuses recipients outside the allowlist, so test data cannot reach real addresses even if the SMTP settings are wrong.
- **Denial of service on exam morning:** rate limiting (off by default), read caching for student lookups (Redis, see DEPLOYMENT.md), background jobs for heavy work.

## Data handling
- Student and faculty personal data: names, emails, USNs, department, seats and duties. No sensitive categories are stored.
- Logs contain request IDs and error summaries, not request bodies.
- Demo data uses a shared password (`Passw0rd!`) and fake names. **Never run the seed in production.**

## Known gaps
- **Refresh tokens and revocation:** a stolen token is valid until it expires (8 hours by default). Mitigation: shorten `JWT_EXPIRE_MINUTES` for production. A revocation list needs Redis and is not built.
- **HTTPS:** terminated at the load balancer; the application does not enforce HTTPS itself.
- **Content-Security-Policy:** not set by the application. Recommended at the load balancer: `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data: blob:; connect-src 'self'`. The React app uses no inline scripts or external resources except the Google font.
- **Password policy:** no complexity or rotation rules beyond the account-owner's choice; password reset is by the Exam Section (the login page links to the mail address).
- **Login load:** PBKDF2 is deliberately slow (about 1–2 s per login on the sandbox). It protects against guessing but makes login the most expensive call during a simultaneous log-in rush; see DEPLOYMENT.md for measurements.
- **Two-factor authentication:** not built.
- **Penetration test:** not performed. Recommended before production use.
