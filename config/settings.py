"""Настройки Django.

Здесь нет чтения `os.environ`: все значения, зависящие от окружения, приходят
из типизированного `AppSettings` (см. `config/env.py`). Разделения на
base/local/prod-модули нет намеренно — окружения отличаются только переменными.
"""

import dj_database_url
import django_stubs_ext

from config.env import get_app_settings

# Делает generic-классы Django (ModelAdmin[Model], QuerySet[Model]) подписываемыми в рантайме.
django_stubs_ext.monkeypatch()

env = get_app_settings()

# ------------------------------------------------------------------ Core
DEBUG = env.debug
SECRET_KEY = env.secret_key.get_secret_value()
ALLOWED_HOSTS = env.allowed_hosts

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # third-party
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    "drf_standardized_errors",
    # local
    "apps.common",
    "apps.catalog",
    "apps.customers",
    "apps.orders",
    "apps.imports",
    "apps.analytics",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# ------------------------------------------------------------------ Database
DATABASES = {
    "default": dj_database_url.parse(
        str(env.database_url),
        conn_max_age=env.database_conn_max_age,
        conn_health_checks=True,
    ),
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ------------------------------------------------------------------ Cache
# Счётчики лимита загрузок должны быть общими для всех процессов web — это Redis.
# Без CACHE_URL (тесты, запуск без Docker) — память процесса.
CACHES = {
    "default": (
        {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": str(env.cache_url)}
        if env.cache_url
        else {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
    ),
}

# ------------------------------------------------------------------ I18N / time
LANGUAGE_CODE = "ru-ru"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# ------------------------------------------------------------------ Static & media
STATIC_URL = "static/"
STATIC_ROOT = env.static_root
MEDIA_URL = "media/"
MEDIA_ROOT = env.media_root
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# ------------------------------------------------------------------ DRF
REST_FRAMEWORK = {
    # Все эндпойнты открыты по условиям задания; закрыть доступ — заменить этот класс.
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
        *(["rest_framework.renderers.BrowsableAPIRenderer"] if DEBUG else []),
    ],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "apps.common.filters.StableOrderingFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "apps.common.pagination.DefaultPageNumberPagination",
    "NUM_PROXIES": env.api_num_proxies,
    # Единый формат ошибок {"type", "errors": [{"code", "detail", "attr"}]} (docs/api.md)
    "EXCEPTION_HANDLER": "drf_standardized_errors.handler.exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_standardized_errors.openapi.AutoSchema",
}
# Размеры страниц читает собственный класс пагинации (а не глобальный PAGE_SIZE DRF),
# чтобы клиент мог менять размер страницы в разумных пределах.
API_PAGE_SIZE = env.api_page_size
API_MAX_PAGE_SIZE = env.api_max_page_size

# ------------------------------------------------------------------ Import
IMPORT_ERROR_POLICY = env.import_error_policy
IMPORT_CHUNK_SIZE = env.import_chunk_size
IMPORT_MAX_FILE_SIZE_MB = env.import_max_file_size_mb
IMPORT_MAX_UNCOMPRESSED_MB = env.import_max_uncompressed_mb
IMPORT_UPLOAD_RATE = env.import_upload_rate
IMPORT_MAX_STORED_ERRORS = env.import_max_stored_errors
# Надёжность фоновой обработки (ADR-0008). Мягкий лимит прерывает импорт штатно, жёсткий —
# страховка. Пока попытка может быть жива (жёсткий лимит + запас), её не передоставляет
# брокер и не перезапускает восстановление.
IMPORT_TASK_TIME_LIMIT_SECONDS = env.import_task_time_limit_seconds
IMPORT_TASK_HARD_TIME_LIMIT_SECONDS = IMPORT_TASK_TIME_LIMIT_SECONDS + 60
IMPORT_PROCESSING_LEASE_SECONDS = IMPORT_TASK_HARD_TIME_LIMIT_SECONDS + 10 * 60
IMPORT_STALE_PENDING_SECONDS = env.import_stale_pending_seconds
IMPORT_RECOVERY_INTERVAL_SECONDS = 5 * 60

_ERRORS_ENUMS = "drf_standardized_errors.openapi_serializers"
SPECTACULAR_SETTINGS = {
    "TITLE": "Orders Analytics API",
    "DESCRIPTION": "Импорт истории заказов из XLSX, чтение данных и сводная аналитика.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    # Схемы ошибок drf-standardized-errors: стабильные имена enum'ов в OpenAPI.
    "ENUM_NAME_OVERRIDES": {
        "OrderStatusEnum": "apps.orders.models.OrderStatus",
        "ImportJobStatusEnum": "apps.imports.models.ImportJobStatus",
        "ValidationErrorEnum": f"{_ERRORS_ENUMS}.ValidationErrorEnum.choices",
        "ClientErrorEnum": f"{_ERRORS_ENUMS}.ClientErrorEnum.choices",
        "ServerErrorEnum": f"{_ERRORS_ENUMS}.ServerErrorEnum.choices",
        "ErrorCode401Enum": f"{_ERRORS_ENUMS}.ErrorCode401Enum.choices",
        "ErrorCode403Enum": f"{_ERRORS_ENUMS}.ErrorCode403Enum.choices",
        "ErrorCode404Enum": f"{_ERRORS_ENUMS}.ErrorCode404Enum.choices",
        "ErrorCode405Enum": f"{_ERRORS_ENUMS}.ErrorCode405Enum.choices",
        "ErrorCode406Enum": f"{_ERRORS_ENUMS}.ErrorCode406Enum.choices",
        "ErrorCode415Enum": f"{_ERRORS_ENUMS}.ErrorCode415Enum.choices",
        "ErrorCode429Enum": f"{_ERRORS_ENUMS}.ErrorCode429Enum.choices",
        "ErrorCode500Enum": f"{_ERRORS_ENUMS}.ErrorCode500Enum.choices",
    },
    "POSTPROCESSING_HOOKS": ["drf_standardized_errors.openapi_hooks.postprocess_schema_enums"],
}

# ------------------------------------------------------------------ Celery
CELERY_BROKER_URL = str(env.celery_broker_url)
CELERY_TASK_ALWAYS_EAGER = env.celery_task_always_eager
CELERY_TASK_EAGER_PROPAGATES = True
# Задача подтверждается после выполнения: при падении воркера брокер передоставит её.
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1  # тяжёлые задачи: не набирать очередь на один воркер
# С acks_late Redis передоставит неподтверждённое сообщение через visibility_timeout:
# он должен быть больше жёсткого лимита задачи, иначе ещё живую попытку запустили бы второй раз.
CELERY_BROKER_TRANSPORT_OPTIONS = {"visibility_timeout": IMPORT_PROCESSING_LEASE_SECONDS}
CELERY_BEAT_SCHEDULE = {
    "recover-stale-import-jobs": {
        "task": "imports.recover_stale_jobs",
        "schedule": float(IMPORT_RECOVERY_INTERVAL_SECONDS),
    },
}
CELERY_TASK_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_IGNORE_RESULT = True  # статус импорта хранится в БД, result backend не нужен

# ------------------------------------------------------------------ Logging
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "console": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "console"},
    },
    "root": {"handlers": ["console"], "level": env.log_level},
    "loggers": {
        "django.db.backends": {"level": "WARNING"},
    },
}

# ------------------------------------------------------------------ Security
# Значения по умолчанию — для HTTP в dev; production включает HTTPS переменными окружения
# (см. README, «Production»). CSRF_COOKIE_HTTPONLY не включаем: по документации Django
# он не даёт защиты, а клиентский JS читает токен из cookie.
SESSION_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_SSL_REDIRECT = env.secure_ssl_redirect
# Healthcheck контейнера ходит по HTTP изнутри — редирект на HTTPS сломал бы его.
SECURE_REDIRECT_EXEMPT = [r"^health/$"]
SECURE_HSTS_SECONDS = env.secure_hsts_seconds
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.secure_hsts_include_subdomains
SECURE_HSTS_PRELOAD = env.secure_hsts_preload
SESSION_COOKIE_SECURE = env.session_cookie_secure
CSRF_COOKIE_SECURE = env.csrf_cookie_secure
CSRF_TRUSTED_ORIGINS = env.csrf_trusted_origins
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if env.use_x_forwarded_proto else None
