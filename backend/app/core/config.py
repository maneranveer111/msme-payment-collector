import logging
import re
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
_SCHEMA_RE = re.compile(r"^[a-z][a-z0-9_]{2,62}$")


def normalize_database_url(url: str) -> str:
    """Normalize a Postgres URL to use the psycopg (v3) SQLAlchemy dialect."""
    if not url:
        return ""
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    DATABASE_URL: str = ""
    DB_SCHEMA: str = ""
    APP_ENV: str = "development"
    APP_BASE_URL: str = "http://localhost:5173"
    TICK_SECRET: str = ""
    DB_CONNECT_TIMEOUT: int = 10
    JWT_SECRET: str = ""
    ACCESS_TOKEN_MINUTES: int = 30
    REFRESH_TOKEN_DAYS: int = 14
    REFRESH_REUSE_GRACE_SECONDS: int = 15
    REGISTRATION_MODE: str = ""
    REGISTRATION_INVITE_CODE: str = ""
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    INTEREST_INCLUDES_GST: bool = True  # VERIFY: whether statutory interest runs on GST
    PARTIAL_PERIOD_METHOD: str = "PRO_RATA_ACTUAL_PERIOD"  # VERIFY: partial-month convention
    ACCEPTANCE_LINK_DAYS: int = 30
    STORAGE_BACKEND: str = "local"
    STORAGE_LOCAL_DIR: str = str(Path(__file__).resolve().parents[2] / ".local_storage")
    S3_ENDPOINT_URL: str = ""
    S3_BUCKET: str = ""
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""
    S3_REGION: str = "auto"
    MAX_UPLOAD_MB: int = 5
    MAX_BUSINESS_STORAGE_MB: int = 200
    CASH_WARN_LIMIT: int = 200000  # VERIFY: legal cash receipt limit with CA
    PAYMENT_ORDER: str = "INTEREST_FIRST"  # VERIFY: default payment allocation order
    STATEMENT_MAX_MB: int = 2
    STATEMENT_MAX_ROWS: int = 5000
    EMAIL_PROVIDER: str = "console"
    RESEND_API_KEY: str = ""
    EMAIL_FROM: str = "reminders@msme-collector.example.com"
    EMAIL_DAILY_CAP: int = 90
    DAILY_RUN_HOUR_IST: int = 9
    SCHEDULER_ENABLED: bool | None = None
    LIMITATION_YEARS: int = 3
    CLAIM_PACK_MAX_MB: int = 25
    CLAIM_INCLUDE_EVIDENCE_FILES: bool = True

    @property
    def is_scheduler_enabled(self) -> bool:
        if self.SCHEDULER_ENABLED is not None:
            return self.SCHEDULER_ENABLED
        return self.APP_ENV.strip().lower() == "production"

    @property
    def effective_registration_mode(self) -> str:
        mode = self.REGISTRATION_MODE.strip().lower()
        if mode in ("open", "invite"):
            return mode
        if self.APP_ENV.strip().lower() == "production":
            return "invite"
        return "open"

    @property
    def sqlalchemy_database_url(self) -> str:
        return normalize_database_url(self.DATABASE_URL)

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


def validate_db_schema(settings: Settings | None = None) -> str:
    """Validate DB_SCHEMA override; only allowed when APP_ENV is 'e2e' or 'test'."""
    cfg = settings or get_settings()
    schema = cfg.DB_SCHEMA.strip()
    if not schema:
        return ""
    env = cfg.APP_ENV.strip().lower()
    if env not in ("e2e", "test"):
        raise RuntimeError(
            f"DB_SCHEMA override is only allowed when APP_ENV is 'e2e' or 'test', got '{cfg.APP_ENV}'."
        )
    if not _SCHEMA_RE.match(schema):
        raise RuntimeError(
            "Invalid DB_SCHEMA name; must match ^[a-z][a-z0-9_]{2,62}$."
        )
    return schema


def validate_production_settings(settings: Settings | None = None) -> None:
    """Fail fast on startup if APP_ENV=production has unsafe or missing configuration.

    Never includes secret values in error messages.
    """
    cfg = settings or get_settings()
    if cfg.APP_ENV.strip().lower() != "production":
        return

    errors: list[str] = []

    if cfg.DB_SCHEMA.strip():
        errors.append("DB_SCHEMA must be empty in production")

    if not cfg.DATABASE_URL.strip():
        errors.append("DATABASE_URL must be set in production")

    if len(cfg.JWT_SECRET.strip()) < 32:
        errors.append("JWT_SECRET must be set and at least 32 characters in production")

    if len(cfg.TICK_SECRET.strip()) < 32:
        errors.append("TICK_SECRET must be set and at least 32 characters in production")

    origins = cfg.cors_origins_list
    if not origins:
        errors.append("CORS_ORIGINS must not be empty in production")
    else:
        for orig in origins:
            low = orig.lower()
            if orig == "*" or "localhost" in low or "127.0.0.1" in low:
                errors.append(
                    "CORS_ORIGINS must not contain '*', localhost, or 127.0.0.1 in production"
                )
                break

    if cfg.STORAGE_BACKEND.strip().lower() == "local":
        errors.append("STORAGE_BACKEND cannot be 'local' in production")

    reg_mode = cfg.effective_registration_mode
    if reg_mode == "invite":
        if len(cfg.REGISTRATION_INVITE_CODE.strip()) < 12:
            errors.append(
                "REGISTRATION_INVITE_CODE must be set and at least 12 characters when REGISTRATION_MODE=invite"
            )
    elif reg_mode == "open":
        logger.warning(
            "APP_ENV=production is running with REGISTRATION_MODE=open; anyone can register."
        )

    base_low = cfg.APP_BASE_URL.strip().lower()
    if not base_low or "localhost" in base_low or "127.0.0.1" in base_low:
        errors.append("APP_BASE_URL must be a public non-localhost URL in production")

    if errors:
        raise RuntimeError("Invalid production configuration: " + "; ".join(errors))
