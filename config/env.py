"""Типизированная конфигурация приложения из переменных окружения.

Единственная точка, где читается окружение (12-factor). Значения валидируются
pydantic при старте: опечатка в переменной или отсутствие обязательного значения
роняет процесс сразу с понятной ошибкой, а не в момент первого запроса.

`config/settings.py` только перекладывает эти значения в формат Django,
а прикладной код читает их через `django.conf.settings` — это позволяет
переопределять их в тестах стандартным `override_settings`.
"""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, PositiveInt, PostgresDsn, RedisDsn, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Перечисление без зависимостей от Django: доменный тип живёт в приложении, а не в конфиге.
from apps.imports.enums import ImportErrorPolicy

BASE_DIR = Path(__file__).resolve().parent.parent

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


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

    # --- Infrastructure
    database_url: PostgresDsn
    database_conn_max_age: int = Field(default=60, ge=0)
    celery_broker_url: RedisDsn = RedisDsn("redis://localhost:6379/0")
    celery_task_always_eager: bool = False

    # --- Files
    media_root: Path = BASE_DIR / "media"
    static_root: Path = BASE_DIR / "staticfiles"

    # --- API
    api_page_size: PositiveInt = 50
    api_max_page_size: PositiveInt = 500

    # --- Import (docs/import.md#настройки)
    import_error_policy: ImportErrorPolicy = ImportErrorPolicy.SKIP_INVALID_ROWS
    import_chunk_size: PositiveInt = 2000
    import_max_file_size_mb: PositiveInt = 100
    import_max_stored_errors: PositiveInt = 1000
    import_task_time_limit_seconds: PositiveInt = 2 * 60 * 60
    import_stale_pending_seconds: PositiveInt = 15 * 60

    @field_validator("allowed_hosts", mode="before")
    @classmethod
    def _split_comma_separated(cls, value: object) -> object:
        """Позволяет задавать список как `ALLOWED_HOSTS=a.com,b.com`."""
        if isinstance(value, str):
            return [host.strip() for host in value.split(",") if host.strip()]
        return value


@lru_cache(maxsize=1)
def get_app_settings() -> AppSettings:
    """Ленивый синглтон: окружение читается один раз за жизнь процесса."""
    return AppSettings()  # type: ignore[call-arg]  # обязательные поля приходят из окружения
