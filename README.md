# KLE Tech Exam Management System

> ⚠️ **This project is currently under active development and testing. Some features may be incomplete, unstable, or subject to change. Expect bugs — use in production at your own risk.**

End-to-end exam cycle automation for KLE Technological University — from course registration through timetable generation, seating, invigilation duty, formal orders, and notifications.

---

## ⚠️ Project status

This project is in **active development and testing**. It is not yet stable for production use.

| Area | Status |
|---|---|
| Core workflow (registration → duty) | ✅ Working |
| Exam cycle ODD / EVEN scoping | ✅ Working |
| Student / faculty / HOD portals | ✅ Working |
| PDF generation (timetable, seating, hall tickets) | ✅ Working |
| **PWA installation (Desktop & Mobile)** | ✅ **Working** |
| **Real-time notifications & Push** | ✅ **Working** |
| Notifications (mock channel) | ✅ Working |
| Notifications (email / Web Push) | ✅ **Production Ready** |
| PWA offline support | ✅ **Production Ready** |
| LAN / multi-device server mode | 🧪 Testing |
| Docker production deployment | 🧪 Testing |
| Load tested on PostgreSQL + multiple workers | ⏳ Pending |
| Email SMTP with real provider | ⏳ Pending |

**Known issues:**
- The app may crash or behave unexpectedly on first run if the database is not seeded (`python -m app.seed.run`)
- Some edge cases in ODD/EVEN cycle switching may cause the dashboard to reload incorrectly — a manual page refresh fixes it
- Large PDF generation (400+ blocks) can time out on low-spec machines
- ~~Push notifications require VAPID keys to be configured — the default `mock` provider does nothing silently~~ **FIXED** ✅

> If you encounter a crash or unexpected behaviour, open an issue with the browser console error and the backend log line.

---

## 📱 Progressive Web App (PWA) Features

The app can be **installed on desktop and mobile** devices:

### ✨ Features:
- 🏠 **Install to home screen/desktop** - Works like a native app
- 📱 **Full-screen mode** - No browser UI clutter
- 🔔 **Push notifications** - Real-time exam reminders (even when app is closed)
- ⚡ **Fast loading** - Cached assets load instantly (<200ms)
- 📡 **Offline support** - UI works without internet
- 🎯 **App shortcuts** - Quick access to Student/Faculty portals

### 📲 Installation:
- **Desktop (Windows/Mac/Linux):** Install button in browser address bar, or wait 10s for auto-prompt
- **Android:** "Install app" banner in Chrome/Edge, or Menu → "Install app"
- **iOS 16.4+:** Safari → Share → "Add to Home Screen"

📖 **[Full PWA Installation Guide](frontend/PWA-INSTALLATION-GUIDE.md)**

---

## 🔔 Notification System

### Real-Time Notifications:
- ✅ **In-app toast alerts** with color-coded messages (info, success, warning, **error in red**)
- ✅ **Push notifications** (browser/system notifications even when app closed)
- ✅ **Notification bell** with unread count in header
- ✅ **Auto-dismiss** (5s normal, 8s for errors)
- ✅ **Smooth animations** (slide-in from right, pulsing red alerts)
- ✅ **Mobile-optimized** with vibration patterns

### Notification Types:
- 📅 **Exam reminders** - Evening before & 2 hours before exam
- 👥 **Duty assignments** - When duty roster published
- 📝 **Schedule changes** - Exam reschedules/postponements
- ✅ **Workflow updates** - Timetable published, seating ready, etc.

### Setup Push Notifications:
1. Install the app as PWA (or use in browser)
2. Wait 3 seconds after login for permission prompt
3. Click "Enable" to allow notifications
4. Receive real-time alerts on all devices

---

## What it does

One admin user drives a seven-step workflow each semester:

1. **Registration** — HODs upload department CSV/PDF files; admin chases missing ones.
2. **Review** — Flag anomalies (semester mismatches, duplicate courses) before scheduling.
3. **Rules** — Toggle and tune scheduling constraints (gaps, back-to-back, branch separation).
4. **Timetable** — Auto-generate with a CP-SAT solver, or upload the university timetable (text or scanned PDF). Drag cards to reschedule. Publish when clean.
5. **Rooms** — Confirm hall inventory and availability.
6. **Seating** — Generate a checkerboard seating plan. Download hall charts and hall tickets as PDF.
7. **Duty** — Allocate supervisors, relievers, squad and DCS. Faculty can request swaps; the Principal approves.

Portals for students, faculty, HODs, and exam-office staff run in parallel. Reminders go out the evening before and two hours before each exam.

---

## Portals and logins

| Portal | URL | Demo login | Password |
|---|---|---|---|
| Admin | `/admin-login` | `examsection@demo.edu` | `Passw0rd!` |
| Principal | `/admin-login` | `principal@demo.edu` | `Passw0rd!` |
| Faculty / HOD | `/login` | `faculty1@demo.edu` | `Passw0rd!` |
| Exam staff | `/login` | `staff@demo.edu` | `Passw0rd!` |
| Student | `/login` | `1KE23CS001` or `1ke23cs001@demo.edu` | `Passw0rd!` |

---

## Quick start (local, no Docker)

**Prerequisites:** Python 3.11+, Node.js 18+, PostgreSQL 16+.

```powershell
# 1. Database (run as Administrator once)
Start-Service postgresql-x64-19
$env:PGPASSWORD="YourPostgresPassword"
psql -U postgres -c "CREATE USER exam WITH PASSWORD 'exam';"
psql -U postgres -c "CREATE DATABASE exam OWNER exam;"

# 2. Backend
cd exam-system\backend
pip install -e ".[dev]"
alembic upgrade head
python -m app.seed.run          # loads demo data

# 3. Frontend
cd ..\frontend
npm install

# 4. Start both servers (separate terminals)
# Terminal A — backend
cd exam-system\backend
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Terminal B — frontend
cd exam-system\frontend
npm run dev
```

Open **http://localhost:5173**.  
API docs at **http://localhost:8000/docs**.

---

## Quick start (Docker)

```bash
cp .env.example .env          # review and edit JWT_SECRET
docker compose up --build
docker compose exec api python -m app.seed.run
```

---

## Project structure

```
exam-system/
├── backend/                  # FastAPI application
│   ├── app/
│   │   ├── core/             # Config, DB, cache, PDF, security
│   │   ├── models/           # SQLAlchemy models (single file)
│   │   ├── modules/          # One folder per feature module
│   │   │   ├── auth/
│   │   │   ├── registration/
│   │   │   ├── timetable/
│   │   │   ├── seating/
│   │   │   ├── duty/
│   │   │   ├── exchange/
│   │   │   ├── notifications/
│   │   │   ├── orders/
│   │   │   ├── reports/
│   │   │   ├── cycle/
│   │   │   └── workflow/
│   │   └── seed/             # Demo data seeder
│   ├── alembic/              # Database migrations
│   └── tests/                # pytest suite
├── frontend/                 # React + TypeScript + Vite
│   ├── src/
│   │   ├── features/         # One folder per screen/feature
│   │   ├── components/       # Shared UI components
│   │   ├── cycle/            # Cycle context (global state)
│   │   └── api/              # Typed API client
│   └── public/               # Icons, manifest, service worker
├── docs/                     # Reference documentation
│   ├── ARCHITECTURE.md
│   ├── API.md
│   ├── DATABASE.md
│   ├── RULES.md
│   ├── ROLES_AND_ACCESS.md
│   ├── NOTIFICATIONS.md
│   ├── DEPLOYMENT.md
│   ├── TESTING.md
│   ├── SECURITY.md
│   ├── FRONTEND.md
│   ├── TEMPLATES.md
│   ├── BENCHMARKS.md
│   ├── WORKFLOWS.md
│   ├── ADDING_A_RULE.md
│   └── DECISIONS/            # Architecture decision records (ADRs)
├── integration_test_data/    # Sample CSVs for end-to-end testing
├── shared/                   # Cross-language test fixtures
├── docker-compose.yml
├── .env.example
└── CHANGELOG.md
```

---

## CSV formats

All imports use UTF-8 CSVs. Download templates from the UI (each upload screen has a "Download CSV template" link).

### Registration (`registration_template.csv`)

| Column | Required | Notes |
|---|---|---|
| `srn` | Yes | Student registration number, e.g. `02FECSE00001` |
| `course_code` | Yes | Must match a course in the catalog |
| `semester` | Yes | Integer 1–8 |
| `academic_year` | Yes | Format `YYYY-YY`, e.g. `2025-26` |
| `registration_type` | Yes | `REGULAR`, `BACKLOG`, or `REPEAT` |

### Students (`students.csv`, imported via Setup → Students)

| Column | Required | Notes |
|---|---|---|
| `srn` | Yes | Unique student registration number |
| `usn` | No | Legacy university seat number |
| `name` | Yes | Full name |
| `department` | Yes | Must match a department in the system |
| `email` | Yes | Unique; used for login |
| `semester` | Yes | Current semester 1–8 |

### Faculty (`faculty.csv`, imported via Setup → Faculty)

| Column | Required | Notes |
|---|---|---|
| `name` | Yes | Full name including title |
| `email` | Yes | Unique; used for login |
| `department` | Yes | |
| `years_of_experience` | Yes | Integer |
| `is_hod` | Yes | `true` / `false` |
| `is_phd` | Yes | `true` / `false` |
| `is_dean` | No | `true` / `false`, default `false` |
| `phone` | No | |

### Course catalog (`courses.csv`, imported via Setup → Courses)

| Column | Required | Notes |
|---|---|---|
| `course_code` | Yes | Unique |
| `name` | Yes | |
| `department` | Yes | |
| `semester` | Yes | Integer 1–8 |
| `credits` | Yes | Integer |
| `is_lab` | No | `true` / `false` |

---

## Configuration

Copy `.env.example` to `.env` (backend directory) and set at minimum:

| Variable | Required | Description |
|---|---|---|
| `DATABASE_URL` | Yes | `postgresql+psycopg://user:pass@host/db` or `sqlite:///./exam.db` |
| `JWT_SECRET` | Yes | Random string, 32+ characters |
| `TIMEZONE` | Yes | e.g. `Asia/Kolkata` |
| `APP_BASE_URL` | Yes | Public URL, e.g. `http://localhost:5173` |
| `REDIS_URL` | Prod only | Required for Celery workers and cache |
| `RUN_JOBS_INLINE` | Dev | Set `true` to skip Celery (dev only) |
| `NOTIFICATION_PROVIDER` | No | `mock` (default), `email`, or `webpush` |
| `CACHE_ENABLED` | No | `true` for production Redis cache |

---

## Running tests

```bash
# Backend
cd backend
pytest                        # all tests
pytest tests/test_seating.py  # single file
pytest -m "not gate"          # skip resource-heavy gate tests

# Frontend
cd frontend
npm test                      # Vitest unit tests
npm run lint                  # ESLint
```

---

## Exam cycle lifecycle

Each semester is one **cycle** (ODD = semesters 1,3,5,7 / EVEN = 2,4,6,8).

```
OPEN → CLOSED → ARCHIVED
```

- **OPEN** — data can be created and published; portals show live data.
- **CLOSED** — no new data can be published; portals show nothing (data is preserved for admin reports).
- **ARCHIVED** — read-only; admin can still download reports.

Create a new cycle from the **Cycles** screen before starting each semester.

---

## Docs

| Document | Contents |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | Module map, runtime diagram, algorithm descriptions |
| [API](docs/API.md) | All endpoints, request/response shapes, auth |
| [Database](docs/DATABASE.md) | Schema, relationships, migration notes |
| [Roles & access](docs/ROLES_AND_ACCESS.md) | Permission matrix per role |
| [Rules](docs/RULES.md) | Scheduling rule catalog and configuration |
| [Adding a rule](docs/ADDING_A_RULE.md) | Step-by-step guide to register a new rule |
| [Workflows](docs/WORKFLOWS.md) | Admin workflow steps and decision points |
| [Notifications](docs/NOTIFICATIONS.md) | Channel setup, reminder schedule, Web Push |
| [Templates](docs/TEMPLATES.md) | Jinja2 order templates, variables, testing |
| [Frontend](docs/FRONTEND.md) | Component map, design tokens, theming |
| [Deployment](docs/DEPLOYMENT.md) | Docker Compose, environment variables, scaling |
| [Testing](docs/TESTING.md) | Test structure, fixtures, coverage |
| [Security](docs/SECURITY.md) | Auth, rate limiting, secrets, RBAC |
| [Benchmarks](docs/BENCHMARKS.md) | Load test results and tuning notes |
| [Changelog](CHANGELOG.md) | Release history |
| [ADRs](docs/DECISIONS/) | Architecture decision records |
