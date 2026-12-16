from functools import lru_cache
from zoneinfo import ZoneInfo

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env", "../.env.example"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str = "development"
    SCHOOL_NAME: str = "Cooperativa Educacional Sarom"
    SCHOOL_TIMEZONE: str = "America/Sao_Paulo"

    SECRET_KEY: str = "ces-sarom-dev-secret-key-change-in-production-2026"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 720
    ALGORITHM: str = "HS256"

    DEFAULT_ADMIN_EMAIL: str = "portaria@cooperativaeducacionalsarom.com"
    DEFAULT_ADMIN_PASSWORD: str = "Sarom@2026!"
    DEFAULT_ADMIN_NAME: str = "Coordenação Portaria CES"

    DEFAULT_DEVICE_ID: str = "portaria-principal-01"
    DEFAULT_DEVICE_NAME: str = "Totem Portaria Principal"
    DEFAULT_DEVICE_TOKEN: str = "ces-device-token-portaria-01"
    DEFAULT_DEVICE_ADAPTER: str = "generic_webhook"

    DATABASE_URL: str = "postgresql+asyncpg://sarom:sarom_postgres_pwd@localhost:5432/portaria_sarom"
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"

    ACCESS_DEBOUNCE_SECONDS: int = 45
    ENTRY_EXIT_LOCK_MINUTES: int = 20
    MIN_DWELL_WARNING_MINUTES: int = 30

    NOTIFICATIONS_ENABLED_DEFAULT: bool = False
    NOTIFICATION_WEBHOOK_URL: str = ""
    NOTIFICATION_WEBHOOK_SECRET: str = ""
    NOTIFICATION_TIMEOUT_SECONDS: int = 8

    @property
    def school_tz(self) -> ZoneInfo:
        return ZoneInfo(self.SCHOOL_TIMEZONE)


@lru_cache
def get_settings() -> Settings:
    return Settings()
