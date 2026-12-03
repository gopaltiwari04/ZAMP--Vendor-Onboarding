from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "VendorGate Ops — Vendor Onboarding SaaS"
    environment: str = Field(default="development", alias="ENVIRONMENT")
    frontend_base_url: str = Field(default="http://localhost:3000", alias="FRONTEND_BASE_URL")

    # Gemini AI
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-2.5-flash", alias="GEMINI_MODEL")
    gemini_fallback_models: str = Field(
        default="gemini-3.5-flash-lite,gemini-3-flash-preview,gemini-3.1-flash-lite",
        alias="GEMINI_FALLBACK_MODELS",
    )

    # Database & Storage
    database_url: str = Field(default="", alias="DATABASE_URL")
    storage_dir: Path = Field(default=BACKEND_ROOT / "data" / "uploads", alias="STORAGE_DIR")
    max_file_size_mb: int = Field(default=15, alias="MAX_FILE_SIZE_MB")

    # S3-Compatible Object Storage (Cloudflare R2 / AWS S3 / Supabase S3)
    s3_endpoint_url: str = Field(default="", alias="S3_ENDPOINT_URL")
    s3_bucket_name: str = Field(default="", alias="S3_BUCKET_NAME")
    s3_access_key_id: str = Field(default="", alias="S3_ACCESS_KEY_ID")
    s3_secret_access_key: str = Field(default="", alias="S3_SECRET_ACCESS_KEY")
    s3_region: str = Field(default="auto", alias="S3_REGION")

    # CORS
    cors_origins: str = Field(
        default="http://localhost:3000,http://127.0.0.1:3000",
        alias="CORS_ORIGINS",
    )

    # Auth & Security
    jwt_secret_key: str = Field(
        default="dev-insecure-jwt-secret-change-in-production-min32",
        alias="JWT_SECRET_KEY",
    )
    resubmit_token_secret: str = Field(
        default="dev-insecure-resubmit-secret-change-in-production",
        alias="RESUBMIT_TOKEN_SECRET",
    )
    jwt_access_ttl_minutes: int = Field(default=60, alias="JWT_ACCESS_TTL_MINUTES")
    jwt_refresh_ttl_days: int = Field(default=7, alias="JWT_REFRESH_TTL_DAYS")
    resubmit_token_ttl_days: int = Field(default=7, alias="RESUBMIT_TOKEN_TTL_DAYS")
    seed_admin_email: str = Field(default="admin@vendorgate.local", alias="SEED_ADMIN_EMAIL")
    seed_admin_password: str = Field(default="AdminDemo123!", alias="SEED_ADMIN_PASSWORD")
    enable_demo_login: bool = Field(default=True, alias="ENABLE_DEMO_LOGIN")
    enable_demo_tools: bool = Field(default=True, alias="ENABLE_DEMO_TOOLS")

    # Email Delivery (Resend + SMTP fallback)
    email_mode: str = Field(default="log_only", alias="EMAIL_MODE")  # live | log_only
    resend_api_key: str = Field(default="", alias="RESEND_API_KEY")
    email_from: str = Field(default="VendorGate Ops <onboarding@resend.dev>", alias="EMAIL_FROM")
    email_override_to: str = Field(default="", alias="EMAIL_OVERRIDE_TO")
    compliance_alert_email: str = Field(
        default="compliance@vendorgate.local", alias="COMPLIANCE_ALERT_EMAIL"
    )
    smtp_host: str = Field(default="", alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT")
    smtp_user: str = Field(default="", alias="SMTP_USER")
    smtp_password: str = Field(default="", alias="SMTP_PASSWORD")

    # Webhooks & Cron
    webhook_signing_secret: str = Field(
        default="dev-webhook-secret-change-in-production",
        alias="WEBHOOK_SIGNING_SECRET",
    )
    cron_secret: str = Field(
        default="dev-cron-secret-change-in-production",
        alias="CRON_SECRET",
    )
    stale_run_timeout_seconds: int = Field(default=300, alias="STALE_RUN_TIMEOUT_SECONDS")
    sla_reminder_hours: int = Field(default=48, alias="SLA_REMINDER_HOURS")

    # Policy constants matching docs/02-policy-and-assumptions.md
    max_resubmissions: int = 3
    bank_letter_max_age_days: int = 180
    w9_max_age_days: int = 365
    coi_near_expiry_warn_days: int = 30
    min_legibility_score: float = 0.65
    min_critical_field_confidence: float = 0.75
    sanctions_fuzzy_threshold: float = 0.90

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"

    @property
    def resolved_database_url(self) -> str:
        raw = (self.database_url or "").strip()
        if not raw:
            db_path = BACKEND_ROOT / "data" / "vendor_onboarding.db"
            db_path.parent.mkdir(parents=True, exist_ok=True)
            return f"sqlite:///{db_path.as_posix()}"
        if raw.startswith("postgres://"):
            raw = raw.replace("postgres://", "postgresql+psycopg://", 1)
        elif raw.startswith("postgresql://") and "+psycopg" not in raw:
            raw = raw.replace("postgresql://", "postgresql+psycopg://", 1)

        if raw.startswith("postgresql+psycopg://"):
            parts = urlsplit(raw)
            query_items = [
                (k, v)
                for k, v in parse_qsl(parts.query, keep_blank_values=True)
                if k.lower() != "pgbouncer"
            ]
            query_keys = {k.lower() for k, _ in query_items}
            host = (parts.hostname or "").lower()
            is_local = host in {"localhost", "127.0.0.1", "::1", "postgres", "db", ""}
            if not is_local and "sslmode" not in query_keys:
                query_items.append(("sslmode", "require"))
            raw = urlunsplit(
                (parts.scheme, parts.netloc, parts.path, urlencode(query_items), parts.fragment)
            )
        return raw

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]
        fb = self.frontend_base_url.strip().rstrip("/")
        if fb and fb not in origins:
            origins.append(fb)
        return origins

    @property
    def gemini_fallback_model_list(self) -> list[str]:
        return [m.strip() for m in self.gemini_fallback_models.split(",") if m.strip()]

    @property
    def gemini_model_chain(self) -> list[str]:
        seen: set[str] = set()
        chain: list[str] = []
        for m in [self.gemini_model.strip(), *self.gemini_fallback_model_list]:
            if m and m not in seen:
                seen.add(m)
                chain.append(m)
        return chain

    @property
    def is_gemini_configured(self) -> bool:
        key = (self.gemini_api_key or "").strip()
        return bool(key) and key != "your_gemini_api_key_here"

    @property
    def is_s3_configured(self) -> bool:
        return bool(
            self.s3_bucket_name.strip()
            and self.s3_access_key_id.strip()
            and self.s3_secret_access_key.strip()
        )

    @property
    def is_resend_configured(self) -> bool:
        key = self.resend_api_key.strip()
        return bool(key) and not key.startswith("re_your_")


settings = Settings()
