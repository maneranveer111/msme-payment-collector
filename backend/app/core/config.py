from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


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
    APP_ENV: str = "development"
    TICK_SECRET: str = ""
    DB_CONNECT_TIMEOUT: int = 10
    JWT_SECRET: str = ""
    ACCESS_TOKEN_MINUTES: int = 30
    REFRESH_TOKEN_DAYS: int = 14
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    INTEREST_INCLUDES_GST: bool = True  # VERIFY: whether statutory interest runs on GST
    PARTIAL_PERIOD_METHOD: str = "PRO_RATA_365"  # VERIFY: partial-month convention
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
    def sqlalchemy_database_url(self) -> str:
        return normalize_database_url(self.DATABASE_URL)

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
