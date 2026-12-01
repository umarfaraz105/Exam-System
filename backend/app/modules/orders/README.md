# orders module

Phase 8: formal orders (question paper setting, supervision duty, valuation).

- `service.py`: order details (supervision from the published roster; QP setting / valuation from `order_assignment`),
  bulk generation job with change detection and revisions, issue (notifications), viewed tracking, preview, template
  management (replace / reset, audited).
- `templates.py`: sandboxed Jinja2 environment, built-in defaults (`app/templates/orders/*.html`) with database
  overrides, sample data, upload validation.
- `tasks.py`: the background generation job. `router.py`: `/admin/orders*`, `/admin/order-assignments*`,
  `/admin/order-templates*`, `/me/orders*`.

PDFs are drawn by `app/core/html_pdf.py` (safe HTML subset) inside the shared ReportLab layout. Docs: `docs/TEMPLATES.md`,
ADR 0014.
