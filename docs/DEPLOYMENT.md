# Deployment

## Options

### Option A — Docker Compose (recommended for production)

```bash
cp .env.example .env     # set JWT_SECRET and review other values
docker compose up --build
docker compose exec api python -m app.seed.run   # first-time only
```

Services started:

| Service | Role | Scaling |
|---|---|---|
| `api` | FastAPI, runs migrations on start | Horizontal, behind a load balancer |
| `worker` | Celery: solver, OCR, seating, duty, PDFs, notifications | Horizontal |
| `beat` | Celery beat: triggers notification dispatch every minute | **Exactly one** |
| `db` | PostgreSQL 16 | Use a managed service in production |
| `redis` | Celery broker + result backend + read cache | Managed or single instance |
| `frontend` | Nginx serving the built React app | Static; replicate freely |

### Option B — Local / LAN server (Windows, no Docker)

Run the backend and frontend directly on the host machine. Other devices on the same network can connect.

**Prerequisites:** Python 3.11+, Node.js 18+, PostgreSQL 16+.

```powershell
# 1. Database setup (run once as Administrator)
Start-Service postgresql-x64-19
$env:PGPASSWORD = "YourPostgresPassword"
& "C:\Program Files\PostgreSQL\19\bin\psql.exe" -U postgres -c "CREATE USER exam WITH PASSWORD 'exam';"
& "C:\Program Files\PostgreSQL\19\bin\psql.exe" -U postgres -c "CREATE DATABASE exam OWNER exam;"

# 2. Backend
cd exam-system\backend
pip install -e ".[dev]"
alembic upgrade head
python -m app.seed.run

# 3. Frontend
cd ..\frontend
npm install

# 4. Open firewall port (run once as Administrator)
New-NetFirewallRule -DisplayName "Exam System API" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow
New-NetFirewallRule -DisplayName "Exam System Frontend" -Direction Inbound -Protocol TCP -LocalPort 5173 -Action Allow

# 5. Start backend (Terminal A)
cd exam-system\backend
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

# 6. Start frontend dev server (Terminal B)
cd exam-system\frontend
npm run dev -- --host 0.0.0.0
```

Other devices on the LAN connect to `http://<your-ip>:5173`.  
Find your IP with `ipconfig` — use the address under your Wi-Fi or Ethernet adapter.

---

## Environment variables

See `.env.example` for all options. Required in every environment:

| Variable | Description |
|---|---|
| `DATABASE_URL` | `postgresql+psycopg://user:pass@host/db` |
| `JWT_SECRET` | Random string, 32+ characters. Never reuse across environments. |
| `TIMEZONE` | e.g. `Asia/Kolkata` |
| `APP_BASE_URL` | Public base URL the browser uses, e.g. `http://10.56.68.158:5173` |

Required in production (not needed with `RUN_JOBS_INLINE=true`):

| Variable | Description |
|---|---|
| `REDIS_URL` | `redis://host:6379/0` |
| `RUN_JOBS_INLINE` | Set `false` in production so Celery workers handle heavy jobs |

Optional:

| Variable | Default | Description |
|---|---|---|
| `NOTIFICATION_PROVIDER` | `mock` | `mock`, `email`, `webpush`, or comma list |
| `CACHE_ENABLED` | `false` | Set `true` to enable Redis read cache for student lookups |
| `RATE_LIMIT_ENABLED` | `false` | Per-IP rate limiting (requires Redis) |
| `STORAGE_BACKEND` | `local` | `local` or `s3` |
| `STORAGE_PATH` | `./store` | Path for local storage |

---

## Notification workers

- Only **one** `beat` process may run at a time. Running two does not duplicate messages (each is claimed atomically), but wastes work.
- Any number of `worker` processes can dispatch concurrently — PostgreSQL's `FOR UPDATE SKIP LOCKED` serialises the claims.
- Without Redis/Celery, set `RUN_JOBS_INLINE=true` and run the notification dispatcher manually:

```bash
cd backend
python -m app.modules.notifications.runner
```

---

## Production checklist

- [ ] `JWT_SECRET` is a long random string, not the example value
- [ ] PostgreSQL is on a managed service with daily backups
- [ ] `CACHE_ENABLED=true` with Redis (reduces DB load for student portal reads)
- [ ] `RATE_LIMIT_ENABLED=true` with Redis (protects the login endpoint)
- [ ] `APP_BASE_URL` matches the public URL exactly (used in notification links)
- [ ] Only **one** `beat` service running
- [ ] `DB_POOL_SIZE` × API workers + `DB_MAX_OVERFLOW` × API workers ≤ PostgreSQL `max_connections`
- [ ] The `storage` volume is included in backups alongside the database

---

## Backups

Restore order: database first, then storage.

```bash
# Backup
pg_dump -U exam exam > exam_$(date +%Y%m%d).sql

# Restore
psql -U exam exam < exam_20260101.sql
```

---

## Load test results

See [BENCHMARKS.md](BENCHMARKS.md) for full results. Summary: on a single CPU core with SQLite, 50 concurrent students produce zero failures. At 200 concurrent the system saturates that core cleanly (503 with `Retry-After`). On production hardware (PostgreSQL, multiple workers, Redis cache) capacity is significantly higher — re-run `backend/loadtest/locustfile.py` before exam day.
