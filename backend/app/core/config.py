from functools import lru_cache
import logging
import secrets
from zoneinfo import ZoneInfo

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


def _ephemeral_secret() -> str:
    return secrets.token_urlsafe(32)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str = "development"
    SCHOOL_NAME: str = "Cooperativa Educacional Sarom"
    SCHOOL_TIMEZONE: str = "America/Sao_Paulo"

    SECRET_KEY: str = Field(
        default_factory=_ephemeral_secret,
        validation_alias=AliasChoices("SECRET_KEY", "JWT_SECRET_KEY"),
    )
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 720
    ALGORITHM: str = "HS256"

    DEFAULT_ADMIN_EMAIL: str = "admin@exemplo.escola.br"
    DEFAULT_ADMIN_PASSWORD: str = Field(default_factory=_ephemeral_secret)
    DEFAULT_ADMIN_NAME: str = "Diretoria & Coordenação CES"

    DEFAULT_CLASSROOM_USER_EMAIL: str = "salas@exemplo.escola.br"
    DEFAULT_CLASSROOM_USER_PASSWORD: str = Field(default_factory=_ephemeral_secret)
    DEFAULT_CLASSROOM_USER_NAME: str = "Acesso Salas de Aula"

    DEFAULT_DEVICE_ID: str = "portaria-principal-01"
    DEFAULT_DEVICE_NAME: str = "Totem Portaria Principal"
    DEFAULT_DEVICE_TOKEN: str = Field(default_factory=_ephemeral_secret)
    DEFAULT_DEVICE_ADAPTER: str = "generic_webhook"

    DATABASE_URL: str = "sqlite+aiosqlite:///:memory:"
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

    # Dispositivo/token padrão compartilhado ou base para leitores USB HID das 14 salas
    DEFAULT_CLASSROOM_DEVICE_ID: str = "salas-usb-hid-hub"
    DEFAULT_CLASSROOM_DEVICE_NAME: str = "Hub Leitores USB 125 kHz (14 Salas)"
    DEFAULT_CLASSROOM_DEVICE_TOKEN: str = Field(default_factory=_ephemeral_secret)

    # Integração Assíncrona com Portal SIGA Activesoft (Coordenação)
    SIGA_ENABLED: bool = False
    SIGA_DRY_RUN: bool = True
    SIGA_BASE_URL: str = "https://siga03.activesoft.com.br/api/v1"
    SIGA_LOGIN_PATH: str = "/login/"
    SIGA_ATTENDANCE_PATH: str = "/api/v1/diario/frequencia/lancar/"
    SIGA_COORD_USERNAME: str = ""
    SIGA_COORD_PASSWORD: str = ""
    SIGA_TIMEOUT_SECONDS: int = 15
    SIGA_MAX_RETRIES: int = 5
    SIGA_WORKER_CONCURRENCY: int = 1
    SIGA_REQUEST_INTERVAL_MS: int = 500
    SIGA_FIXTURES_DIR: str = "docs/siga_fixtures"
    SIGA_LINKS_FILE: str = "docs/siga_fixtures/academic_links.json"

    @model_validator(mode="after")
    def _sanitize_missing_or_placeholder_secrets(self) -> "Settings":
        """
        Garante que valores vazios ou placeholders 'CHANGE_ME_*' nunca sejam usados
        como senha/token real, substituindo-os por segredos efêmeros seguros em memória
        sem derrubar o boot de containers já provisionados.
        """
        for field_name in (
            "SECRET_KEY",
            "DEFAULT_ADMIN_PASSWORD",
            "DEFAULT_CLASSROOM_USER_PASSWORD",
            "DEFAULT_DEVICE_TOKEN",
            "DEFAULT_CLASSROOM_DEVICE_TOKEN",
        ):
            val = (getattr(self, field_name, "") or "").strip()
            if not val or "CHANGE_ME" in val.upper():
                if self.APP_ENV.strip().lower() == "production":
                    logger.warning(
                        "Variável '%s' vazia ou com placeholder em produção; "
                        "gerando segredo aleatório seguro em memória. Defina um valor fixo no .env.",
                        field_name,
                    )
                setattr(self, field_name, _ephemeral_secret())
        return self

    @property
    def school_tz(self) -> ZoneInfo:
        return ZoneInfo(self.SCHOOL_TIMEZONE)


@lru_cache
def get_settings() -> Settings:
    return Settings()
