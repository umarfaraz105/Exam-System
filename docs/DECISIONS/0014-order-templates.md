# ADR 0014: Order templates as sandboxed Jinja2 HTML drawn by a safe subset renderer

## Context
The spec asks for order templates as Jinja2 HTML, replaceable by an admin with no code change. WeasyPrint was removed
because it needs GTK/Pango and failed on Windows, and PDFs are now drawn with ReportLab. Admin-uploaded HTML must not
be able to read files, reach the network, or run code on the server.

## Decision
- Keep **Jinja2** (pure Python) in an `ImmutableSandboxedEnvironment` with autoescape and `StrictUndefined`.
- Draw the resulting HTML with a **small subset renderer** (`app/core/html_pdf.py`, standard library parser) into
  ReportLab flowables, inside the same header/footer as every other report.
- Store replacements in the database (`order_template`); defaults ship in the package.
- Validate every upload by rendering it with sample data for each order type that uses it.
- Detect changes with a content hash (details + template + settings); only changed orders get a new revision.

## Alternatives considered
- **WeasyPrint:** full CSS, but needs system libraries (the Windows failure that motivated the ReportLab move).
- **xhtml2pdf:** more HTML/CSS, pure Python, but a large dependency tree and it fetches linked resources unless
  carefully restricted; more surface for admin-uploaded content.
- **Templates in a custom format (YAML/Markdown):** simpler, but departs from the spec's Jinja2 HTML.

## Consequences
- Official templates must use the supported tags (documented in TEMPLATES.md); complex CSS layouts cannot be reproduced.
- No external resource can ever be loaded; images must be embedded as data URIs.
- Works identically on Windows, macOS, Linux and Docker with pure-Python dependencies.
