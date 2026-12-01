# Order templates

The three formal orders (question paper setting, supervision duty, valuation) are produced from **Jinja2 HTML templates**.
An admin can replace any template from **Orders → Templates** with no code change; the next generation uses it. The
shipped versions are clean placeholders until the official college templates arrive.

| Template | Used by | File (built-in default) |
|---|---|---|
| `base.html` | all three orders: letterhead, reference line, addressee, signature block | `backend/app/templates/orders/base.html` |
| `supervision.html` | supervision duty orders | `backend/app/templates/orders/supervision.html` |
| `qp_setting.html` | question paper setting orders | `backend/app/templates/orders/qp_setting.html` |
| `valuation.html` | valuation orders | `backend/app/templates/orders/valuation.html` |

The three order templates `{% extends "base.html" %}` and fill two blocks: `heading` and `body`. Replacing `base.html`
changes all orders at once.

## How replacement works
1. Download the current template (Orders → Templates → **Current**), edit it, and upload it (**Upload replacement**).
2. The upload is checked before it is stored: Jinja2 syntax (with the line number), unknown placeholders (strict), the
   sandbox (no access to Python internals), and that the result can be drawn as a PDF. A rejected upload changes nothing.
3. **Preview one** on an order tab renders one order with the current data and templates, saving nothing.
4. **Generate orders** again. Every order whose template or data changed gets a new revision (`…/0007-R1`) marked
   "Revised order" (`revised`, `revision` placeholders); unchanged orders stay as they are.
5. **Reset to default** removes the replacement.

Replacements are stored in the database (`order_template`), so every API server and worker uses the same version; no
file needs to be copied into containers.

## Placeholders
Common to every order:

| Placeholder | Meaning |
|---|---|
| `institution`, `college.name`, `college.address` | institution name; address from the rule `orders.college_address` |
| `academic_year` | e.g. 2025-26 |
| `order_no` | e.g. `EXAM/2025-26/SUP/0007`, revisions `EXAM/2025-26/SUP/0007-R1`; prefix from `orders.reference_prefix` |
| `issue_date` | the date the PDF was generated (orders are not redrawn when issued), e.g. 02 Nov 2026 |
| `revision`, `revised` | 0 for the first version; `revised` is true from revision 1 |
| `faculty.name`, `faculty.department`, `faculty.email`, `faculty.years`, `faculty.is_hod`, `faculty.is_dean`, `faculty.is_phd` | the addressee |
| `signatory.name`, `signatory.title` | from `orders.signatory_name` (empty = the Principal's account name) and `orders.signatory_title` |
| `reference_prefix` | the order number prefix |

`supervision.html`:

| Placeholder | Meaning |
|---|---|
| `duties` | list, in date and session order, each with: `date` (ISO), `date_text`, `day` (Monday…), `session` (FN/AN, machine code), `session_label` (`AM session` / `PM session`), `start_time`, `end_time` (24-hour `HH:MM`, machine values), `start_time_label`, `end_time_label` (`9:30 AM`, `2:00 PM`; empty when there is no time), `duty_type` (SUPERVISOR, RELIEVER, SQUAD, DCS), `duty_label`, `where` (e.g. "Block 3 · EC E103" or "Blocks 1-5"), `block_no`, `room_no`, `building`, `scope` |
| `total_duties` | number of duties |
| `report_minutes_before` | rule `orders.report_minutes_before` (default 30) |

`qp_setting.html`:

| Placeholder | Meaning |
|---|---|
| `courses` | list, each with `course_code`, `course_name`, `department`, `credits`, `max_marks`, `duration` (e.g. "3 h", from the credit rules), `due_date`, `remarks` |
| `total` | number of papers |

`valuation.html`:

| Placeholder | Meaning |
|---|---|
| `courses` | as above plus `scripts` (registered students, split evenly when a course has several evaluators) and `exam_date` |
| `total`, `total_scripts` | number of courses and scripts |

Use `{{ value }}` to print and `{% for d in duties %}…{% endfor %}` for lists. Values are HTML-escaped automatically.
Filters such as `{{ c.due_date or "As notified" }}` and `{% if revised %}` work as in standard Jinja2.

## Supported HTML
Templates are drawn by a safe subset renderer (pure Python; no browser engine, no system libraries, works on Windows):

| Kind | Supported |
|---|---|
| Blocks | `h1` `h2` `h3` `p` `div` `blockquote` `table` (`tr` `th` `td`, `thead`/`tbody`) `ul` `ol` `li` `hr` `img` `br` |
| Inline | `b`/`strong` `i`/`em` `u` `small` `sup` `sub` `span`; `a` shows its text |
| Classes | `center` `right` `justify` `left` (alignment), `muted`, `small`, `red`, `signature` (signature block, kept together), `keep` (keep together), `page-break`, `spacer` (`height` in mm), `plain` (table without lines) |
| Attributes | `table widths="20,30,50"` (relative column widths), `img width` / `height` in mm, `style="text-align: …"` |
| Images | only embedded `data:image/png;base64,…` or `data:image/jpeg;base64,…` up to 1.5 MB (e.g. a seal or a signature scan) |

Not supported: CSS stylesheets and most inline CSS, `colspan`/`rowspan`, external images, fonts or links. `script`,
`style` and similar content is dropped. Nothing in a template can read a file or contact a URL.

**When the official templates arrive:** they will need to be expressed with the tags above. A Word or PDF letterhead
can be reproduced with a `plain` table for the header, an embedded logo image and the signature block; ask for help
if a layout cannot be expressed.

## Times in templates (Phase 10D)
People read 12-hour times and AM/PM sessions. The built-in `supervision.html` uses `{{ d.session_label }}` and `{{ d.start_time_label }}{% if d.end_time_label %} – {{ d.end_time_label }}{% endif %}`. Use the `*_label` fields in any template you upload. A template that still prints `d.session`, `d.start_time` or `d.end_time` keeps working but shows the 24-hour machine values (`FN`, `09:30`), because those fields did not change.
