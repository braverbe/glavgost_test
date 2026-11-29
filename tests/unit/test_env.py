"""Тесты типизированной конфигурации из переменных окружения."""

from typing import Any

import pytest
from pydantic import ValidationError

from apps.imports.enums import ImportErrorPolicy
from config.env import AppSettings

REQUIRED_ENV = {
    "SECRET_KEY": "secret",
    "DEBUG": "true",  # короткий ключ допустим только с DEBUG (см. тесты ниже)
    "DATABASE_URL": "postgres://user:pass@db:5432/orders",
}


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """Окружение только с обязательными переменными и без чтения .env-файла."""
    for name in AppSettings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    for name, value in REQUIRED_ENV.items():
        monkeypatch.setenv(name, value)
    return monkeypatch


def build_settings() -> AppSettings:
    return AppSettings(_env_file=None)  # type: ignore[call-arg]


def test_reads_values_from_environment(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("DEBUG", "true")
    clean_env.setenv("API_PAGE_SIZE", "25")

    app_settings = build_settings()

    assert app_settings.debug is True
    assert app_settings.api_page_size == 25
    assert app_settings.secret_key.get_secret_value() == "secret"


def test_allowed_hosts_accepts_comma_separated_string(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("ALLOWED_HOSTS", "api.example.com, localhost ,")

    assert build_settings().allowed_hosts == ["api.example.com", "localhost"]


def test_missing_required_variable_fails_fast(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.delenv("SECRET_KEY")

    with pytest.raises(ValidationError, match="secret_key"):
        build_settings()


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DATABASE_URL", "mysql://user:pass@db/orders"),
        ("API_PAGE_SIZE", "0"),
        ("LOG_LEVEL", "VERBOSE"),
    ],
)
def test_invalid_value_fails_fast(clean_env: pytest.MonkeyPatch, name: str, value: str) -> None:
    clean_env.setenv(name, value)

    with pytest.raises(ValidationError):
        build_settings()


def test_secret_key_is_not_leaked_in_repr(clean_env: pytest.MonkeyPatch) -> None:
    assert "secret" not in repr(build_settings().secret_key)


def test_import_error_policy_is_read_from_environment(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("IMPORT_ERROR_POLICY", "abort_on_error")

    assert build_settings().import_error_policy is ImportErrorPolicy.ABORT_ON_ERROR


def test_unknown_import_error_policy_fails_fast(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("IMPORT_ERROR_POLICY", "ignore_everything")

    with pytest.raises(ValidationError, match="import_error_policy"):
        build_settings()


def test_test_environment_is_pinned(settings: Any) -> None:
    """Тесты не зависят от .env и окружения хоста: поведение задано в [tool.pytest_env]."""
    assert settings.IMPORT_ERROR_POLICY == "skip_invalid_rows"
    assert settings.IMPORT_CHUNK_SIZE == 2000
    assert settings.API_PAGE_SIZE == 50
    assert settings.DEBUG is False


STRONG_KEY = "prod-like-key-0123456789-abcdefghijklmnopqrstuvwxyz-ABCDEFGHIJ"


@pytest.mark.parametrize(
    "weak_key",
    ["short", "x" * 60, "django-insecure-" + "abcdefghij" * 5],
)
def test_weak_secret_key_is_rejected_without_debug(
    clean_env: pytest.MonkeyPatch, weak_key: str
) -> None:
    """Те же правила, что у Django security.W009: от 50 символов, от 5 разных, без
    префикса django-insecure-. Слабый ключ в production — ошибка запуска, а не предупреждение."""
    clean_env.setenv("SECRET_KEY", weak_key)
    clean_env.setenv("DEBUG", "false")

    with pytest.raises(ValidationError, match="SECRET_KEY"):
        build_settings()


def test_weak_secret_key_is_allowed_with_debug(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("SECRET_KEY", "short")
    clean_env.setenv("DEBUG", "true")

    assert build_settings().debug is True


def test_https_settings_come_from_environment(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("SECRET_KEY", STRONG_KEY)
    clean_env.setenv("SECURE_SSL_REDIRECT", "true")
    clean_env.setenv("SECURE_HSTS_SECONDS", "31536000")
    clean_env.setenv("CSRF_TRUSTED_ORIGINS", "https://a.example.com, https://b.example.com")
    clean_env.setenv("USE_X_FORWARDED_PROTO", "true")

    app_settings = build_settings()

    assert app_settings.secure_ssl_redirect is True
    assert app_settings.secure_hsts_seconds == 31536000
    assert app_settings.csrf_trusted_origins == ["https://a.example.com", "https://b.example.com"]
    assert app_settings.use_x_forwarded_proto is True
