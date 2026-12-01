"""Application settings loaded from environment variables (.env)."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed settings. All values overridable via env; see .env.example."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Exam Management System"
    environment: str = "dev"
    database_url: str = "postgresql+psycopg://exam:exam@db:5432/exam"
    redis_url: str = "redis://redis:6379/0"
    jwt_secret: str = "change-me"
    jwt_expire_minutes: int = 480
    # Delivery channels, comma separated: "mock" (default: DB log + dev inbox, nothing leaves the server),
    # "webpush", "email". Real channels are switched on by config only.
    notification_provider: str = "mock"
    app_env: str = "development"  # development | test | production (shown in error reports)
    # Phase 6: demo students and demo logins only when this is true AND not production (python -m app.seed.run).
    allow_demo_seed: bool = False
    sentry_dsn: str = ""  # optional error tracking; needs `pip install sentry-sdk`
    # Database connection pool (PostgreSQL). Size it as: workers x (pool_size + max_overflow) <= server max_connections.
    db_pool_size: int = 20
    db_max_overflow: int = 40
    db_pool_timeout_s: int = (
        10  # wait this long for a free connection, then answer 503 (not a 30 s hang)
    )
    # Rate limiting (Redis fixed window per client IP; needs REDIS_URL). Fails open if Redis is unreachable.
    rate_limit_enabled: bool = False
    rate_limit_login_per_minute: int = 10  # login attempts per IP per minute
    rate_limit_api_per_minute: int = (
        600  # other API calls per IP per minute (exam-morning lookups are many)
    )
    timezone: str = (
        "Asia/Kolkata"  # exam dates/times are local; reminders are computed in this zone
    )
    app_base_url: str = "http://localhost:5173"  # links in push/email messages
    # Email (only used when "email" is in notification_provider). Never point this at the institutional server
    # during development; recipients must also match email_recipient_allowlist.
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = False
    smtp_from: str = "exams@example.org"
    email_recipient_allowlist: str = r"^[^@]+@(demo\.edu|example\.(com|org))$"
    # Web Push (only used when "webpush" is in notification_provider); generate keys with `vapid --gen`.
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = "mailto:exams@example.org"
    storage_backend: str = "local"  # local | s3
    storage_path: str = "/data/storage"
    registration_async_bytes: int = 1_000_000  # files larger than this are parsed by a worker
    max_upload_bytes: int = 20_000_000
    run_jobs_inline: bool = False  # tests/dev: run background jobs synchronously
    cache_enabled: bool = True
    ocr_engine: str = "v1"  # OCR engine version: "v1" (text layer + line OCR) or "v2" (grid detection + per-cell confidence)
    # OCR v2 configuration (image preprocessing and grid detection parameters)
    ocr_dpi: int = 300  # DPI for PDF rasterization in v2 engine
    ocr_grid_success_threshold: float = (
        0.5  # minimum grid cell detection success rate; fallback to v1 if below
    )


settings = Settings()
