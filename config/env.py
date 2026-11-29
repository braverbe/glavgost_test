"""Типизированная конфигурация приложения из переменных окружения.

Единственная точка, где читается окружение (12-factor). Значения валидируются
pydantic при старте: опечатка в переменной или отсутствие обязательного значения
роняет процесс сразу с понятной ошибкой, а не в момент первого запроса.

`config/settings.py` только перекладывает эти значения в формат Django,
а прикладной код читает их через `django.conf.settings` — это позволяет
переопределять их в тестах стандартным `override_settings`.
"""

import re
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    Field,
    PositiveInt,
    PostgresDsn,
    RedisDsn,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Перечисление без зависимостей от Django: доменный тип живёт в приложении, а не в конфиге.
from apps.imports.enums import ImportErrorPolicy

BASE_DIR = Path(__file__).resolve().parent.parent

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
_RATE_PATTERN = re.compile(r"\d+/(s|sec|second|m|min|minute|h|hour|d|day)")


class AppSettings(BaseSettings):
    """Настройки приложения. Имя поля = имя переменной окружения в верхнем регистре."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        frozen=True,
    )

    # --- Django core
    debug: bool = False
    secret_key: SecretStr
    allowed_hosts: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["localhost", "127.0.0.1"]
    )
    log_level: LogLevel = "INFO"

    # --- HTTPS и безопасность (manage.py check --deploy без предупреждений в production)
    secure_ssl_redirect: bool = False
    secure_hsts_seconds: int = Field(default=0, ge=0)
    secure_hsts_include_subdomains: bool = False
    secure_hsts_preload: bool = False
    session_cookie_secure: bool = False
    csrf_cookie_secure: bool = False
    csrf_trusted_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    #: За reverse proxy, который терминирует TLS и передаёт X-Forwarded-Proto.
    use_x_forwarded_proto: bool = False

    # --- Infrastructure
    database_url: PostgresDsn
    database_conn_max_age: int = Field(default=60, ge=0)
    celery_broker_url: RedisDsn = RedisDsn("redis://localhost:6379/0")
    celery_task_always_eager: bool = False
    #: Общий для процессов кэш (Redis) — для счётчиков лимита загрузок. Без него — память процесса.
    cache_url: RedisDsn | None = None

    # --- Files
    media_root: Path = BASE_DIR / "media"
    static_root: Path = BASE_DIR / "staticfiles"

    # --- API
    api_page_size: PositiveInt = 50
    api_max_page_size: PositiveInt = 500
    #: Сколько доверенных прокси стоит перед приложением: по ним DRF берёт IP клиента
    #: из X-Forwarded-For. 0 — только REMOTE_ADDR (заголовок клиента не учитывается).
    api_num_proxies: int = Field(default=0, ge=0)

    # --- Import (docs/import.md#настройки)
    import_error_policy: ImportErrorPolicy = ImportErrorPolicy.SKIP_INVALID_ROWS
    import_chunk_size: PositiveInt = 2000
    import_max_file_size_mb: PositiveInt = 100
    import_max_uncompressed_mb: PositiveInt = 2048
    #: Лимит загрузок с одного IP в формате DRF («10/minute»); пусто — без лимита.
    import_upload_rate: str = "10/minute"
    import_max_stored_errors: PositiveInt = 1000
    import_task_time_limit_seconds: PositiveInt = 2 * 60 * 60
    import_stale_pending_seconds: PositiveInt = 15 * 60

    @field_validator("import_upload_rate")
    @classmethod
    def _check_rate_format(cls, value: str) -> str:
        value = value.strip()
        if value and not _RATE_PATTERN.fullmatch(value):
            raise ValueError("ожидается «число/период», например 10/minute, или пустая строка")
        return value

    @field_validator("allowed_hosts", "csrf_trusted_origins", mode="before")
    @classmethod
    def _split_comma_separated(cls, value: object) -> object:
        """Позволяет задавать список через запятую: `ALLOWED_HOSTS=a.com,b.com`."""
        if isinstance(value, str):
            return [host.strip() for host in value.split(",") if host.strip()]
        return value

    @model_validator(mode="after")
    def _require_strong_secret_key_without_debug(self) -> "AppSettings":
        """Правила Django security.W009, но как ошибка запуска: слабый ключ в production
        позволяет подделывать подписи (сессии, токены сброса пароля)."""
        key = self.secret_key.get_secret_value()
        weak = len(key) < 50 or len(set(key)) < 5 or key.startswith("django-insecure-")
        if not self.debug and weak:
            raise ValueError(
                "SECRET_KEY слишком слабый для DEBUG=false: нужно не меньше 50 символов, "
                "не меньше 5 разных и без префикса django-insecure-"
            )
        return self


@lru_cache(maxsize=1)
def get_app_settings() -> AppSettings:
    """Ленивый синглтон: окружение читается один раз за жизнь процесса."""
    return AppSettings()  # type: ignore[call-arg]  # обязательные поля приходят из окружения
