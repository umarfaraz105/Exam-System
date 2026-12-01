# workflow module

Read models for the admin dashboard and the role portals; no scheduling happens here.

- `service.py`: the seven-step dashboard (status derived from the engines' tables plus manual sign-offs for review, rules and rooms), department uploads with HOD names, open warnings, reminders, review summary, clash matrix, course edits, rule catalog and presets.
- `portal.py`: student's courses and notifications, HOD overview, notification text.
- `router.py`: the endpoints listed under "Workflow and portals" in `docs/API.md`.
