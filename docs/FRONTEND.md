# Frontend

React 18 + TypeScript (strict) + Tailwind 3 + React Router 6, built with Vite 5.

```bash
cd frontend
npm install
npm run dev      # dev server on :5173, proxies /api → localhost:8000
npm run lint     # tsc + ESLint
npm test         # Vitest unit tests
npm run build    # production build → dist/
```

---

## Directory layout

```
frontend/src/
├── api/
│   └── client.ts          # fetch wrapper — bearer token, JSON, ApiError, 401 handler, download
├── auth/
│   ├── AuthContext.tsx     # AuthProvider, useAuth, login state
│   └── RequireAuth.tsx     # route guard (required role whitelist)
├── components/
│   ├── ui.tsx              # Shared components: Button, Badge, Card, Spinner, ErrorBox, ...
│   ├── Layout.tsx          # Admin shell (header, cycle selector, nav, outlet)
│   ├── Brand.tsx           # Logo, Footer
│   └── FileDrop.tsx        # Drag-and-drop file upload zone
├── cycle/
│   └── CycleContext.tsx    # Global cycle selector — year, currentCycle, setCycleById, refreshCycles
├── features/
│   ├── cycles/             # Cycle history and lifecycle (create, close, archive)
│   ├── duty/               # Duty allocation, leave, faculty portal
│   ├── exchange/           # Duty swap request flow
│   ├── notifications/      # Notification inbox and push subscription
│   ├── orders/             # Formal order generation and download
│   ├── portals/            # Student, Faculty, HOD, Staff portal screens
│   ├── registration/       # Upload → validate → confirm
│   ├── reports/            # PDF/CSV download for all outputs
│   ├── review/             # Data review and sign-off
│   ├── rooms/              # Room and hall inventory
│   ├── rules/              # Scheduling rule toggles and presets
│   ├── seating/            # Seating plan generation and charts
│   ├── setup/              # Catalog, students, faculty data import
│   ├── timetable/          # Timetable generation, OCR review, drag-to-reschedule
│   └── workflow/           # Admin dashboard (seven-step workflow)
├── lib/
│   ├── time.ts             # fmtTime / fmtRange / sessionLabel (mirrors backend timefmt.py)
│   └── calendar.ts         # Date helpers
├── pages/
│   └── Login.tsx           # Role-based login (admin vs portal)
└── theme/
    └── tokens.css          # CSS variables — the single source of all colours
```

---

## Design tokens

`src/theme/tokens.css` is the only place colours are defined. Tailwind utilities (`bg-brand`, `text-ink`, `border-line`, ...) are mapped from these variables in `tailwind.config.js`.

| Token | Value | Used for |
|---|---|---|
| `--brand` | `#C8102E` | KLE red — primary actions, links, borders |
| `--brand-dark` | `#9E0B23` | Hover states, dark accents |
| `--brand-light` | `#FDECEE` | Light red tint backgrounds |
| `--brand-deep` | login left panel | Specific to the login screen |
| `--ink` | near-black | Body text |
| `--ink-muted` | grey | Secondary text, labels |
| `--surface` | white | Card and panel backgrounds |
| `--surface-alt` | off-white `#F8F8F8` | Alternating row tints |
| `--line` | light grey | Borders and dividers |

**Rule:** never hard-code a hex colour in component files. A test fails if any hex appears in `src/` (outside `tokens.css` comments).

---

## Exam cycle context

`CycleContext.tsx` holds the globally selected cycle. Every admin screen reads `useCycle()` to get the current `year` and `currentCycle`.

```ts
const { year, currentCycle, refreshCycles, setCycleById } = useCycle();
```

- `currentCycle` — full cycle object including `status` (`OPEN` / `CLOSED` / `ARCHIVED`) and `term` (`ODD` / `EVEN`).
- `refreshCycles(newId?)` — re-fetches the accessible cycle list from the server and optionally switches to a new cycle. Call after create, close, or archive — no manual page reload needed.
- The cycle dropdown in the header only shows cycles accessible to the current user role (non-admin users only see OPEN cycles).

---

## Time formatting

`src/lib/time.ts` exports three helpers used on every screen and in every PDF:

| Function | Input | Output |
|---|---|---|
| `fmtTime("09:30")` | 24-h string | `9:30 AM` |
| `fmtRange("09:30", "12:30")` | 24-h pair | `9:30 AM – 12:30 PM` |
| `sessionLabel("FN")` | FN / AN / MORNING / AFTERNOON | `AM session` |
| `sessionLabel("FN", true)` | same, compact | `AM` |

These produce identical output to `backend/app/core/timefmt.py`. Both are tested against the shared fixture in `shared/time_format_cases.json`. A test fails if any component calls `toLocaleTimeString` or draws a raw `start_time` / `session` field directly.

API values, URLs, and `data-testid` attributes keep `FN` / `AN` and `HH:MM` format throughout.

---

## PWA

The app ships a service worker and web manifest for installability.

| File | Purpose |
|---|---|
| `public/manifest.webmanifest` | App name, icons (192 and 512 px), theme colour, standalone display |
| `public/sw.js` | Handles Web Push notifications and notification-click events |
| `src/push.ts` | VAPID push subscription registration |

The manifest `theme_color` matches `--brand` (`#C8102E`). To enable push notifications, set `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, and `VAPID_SUBJECT` in `.env` and set `NOTIFICATION_PROVIDER=webpush`.

---

## Component conventions

- All shared components live in `src/components/ui.tsx`. Import from there, not directly from individual files.
- `cx(...)` is the class-name merge utility (re-exported from `ui.tsx`).
- Forms use `inputCls` from `ui.tsx` for consistent styling and 16 px font size on mobile (prevents iOS zoom).
- Every interactive element has a minimum 44 px height on phones (`max-sm:min-h-[44px]`).
- Loading states use `<Spinner />`. Errors use `<ErrorBox message={...} />`. Empty states use `<EmptyState>`.
