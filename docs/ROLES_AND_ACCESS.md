# Roles and access
Roles: **ADMIN** (Exam Section; `is_principal` flags the Principal), **FACULTY** (teachers; flags is_hod, is_dean, is_phd; a HOD is a faculty member with `is_hod`), **STAFF** (Exam Office operations: hall readiness, printing; no planning rights), **STUDENT** (view-only).
Source of truth: `backend/app/modules/auth/permissions.py` (`MATRIX`). Endpoints use `require_perm(Perm.X)`; missing token -> 401, missing permission -> 403.

| Permission | ADMIN | FACULTY | STUDENT |
|---|:-:|:-:|:-:|
| rules:read / rules:write | Y | - | - |
| audit:read | Y | - | - |
| students:list | Y | Y | - |
| exam:postpone (postponement + emergency holiday; only ADMIN) | Y | - | - |
| timetable:publish (generate, upload, edit, publish drafts), duty:publish | Y | - | - |
| registration:upload (faculty must be `is_hod`, own department only; admin any, must pass `department`) | Y | Y (HOD) | - |
| registration:status, registration:manage (manual/cross-department rows, upload review list) | Y | - | - |
| duty:publish (generate, publish, clear duty rosters; ADMIN), leave:manage (record / remove faculty leave, list faculty; ADMIN) | Y | - | - |
| duty:view_own (`/me/duties`: only my own published duties) | Y (none of their own) | Y | - |
| rooms:manage (room usable capacity, per-session availability, seating report/settings) | Y | - | - |
| session times (`/admin/sessions`, via rules:read/write) | Y | - | - |
| duty:view_own, exchange:request | Y | Y | - |
| timetable:view | Y | Y | Y |
| seating:view (block charts, attendance, hall tickets, student lookup) | Y | Y | Y (own seat only) |
| reports:view (timetable, seating, duty roster, workload, bundle) | Y | - | Staff only: Y |
| ops:manage (hall checklist: ready, seating printed, attendance printed) | Y | - | Staff only: Y |
| hod:view (`/hod/overview`; also needs `is_hod`) | - | Y (HODs) | - |
| exchange:decide (Principal dashboard; approval also needs `is_principal`) | Y (Principal only for approve/reject) | - | - |
| workflow sign-off (review, rules, rooms), presets, course edits, reminders | Y | - | - |
| orders:manage (assignments, generate, issue, templates, preview, any order PDF) | Y | - | - |
| orders:view_own (`/me/orders`: my issued orders; first download marks VIEWED) | - | Y | - |
| notify:manage (delivery log / dev inbox, send due now, rebuild reminders, retry dead letters) | Y | - | - |
| own notifications and push subscriptions (`/me/notifications`, `/me/push-subscriptions`) | every signed-in user | | |
| seat:view_own | Y | - | Y |

Notes:
- Exchange final approval is Principal-only (`is_principal`), enforced in the service layer (`exchange/service.py`) and covered by tests. The Exam Section admin can view the exchange dashboard but cannot approve.
- Login: the public page offers Staff / HOD / Faculty / Student; `/admin-login` is the only way to sign in as an administrator. A wrong-portal attempt returns the same status (401) and the same text ("Invalid credentials") as a wrong password; it does not count as a failed password. Five consecutive wrong passwords lock the account for 15 minutes (`user_account.locked_until`): the fifth wrong password still answers 401, the next attempt (even with the right password) answers 423. Students may sign in with the SRN (stored in `usn`) in any letter case, or with their email.
- Admin actions are audit-logged (`audit_log`), including workflow sign-offs, rule presets, course edits, room layout changes, hall checklist updates, reminders and every exchange step.
