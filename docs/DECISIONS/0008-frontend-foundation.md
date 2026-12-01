# ADR-0008 Frontend foundation
Decision: Vite + React + strict TypeScript + Tailwind 3 + react-router 6. Theme lives only in CSS variables (`tokens.css`) mapped to Tailwind utilities, so the official theme replaces placeholders in one file. Token kept in sessionStorage (cleared on tab close, no cookies, no CSRF surface); a 401 logs out. Vite proxies `/api` (no CORS). Tests: Vitest + Testing Library.
Alternatives: Tailwind 4 / CSS-in-JS (less stable ecosystem for the constraints here); localStorage tokens (longer-lived exposure).
Consequences: XSS would still expose the token (mitigation: no raw HTML rendering anywhere; a Content-Security-Policy header (not set by the app yet; see SECURITY.md)). Refresh tokens are a Phase 9 hardening item.
