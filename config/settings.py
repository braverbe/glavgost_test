"""Настройки Django.

Здесь нет чтения `os.environ`: все значения, зависящие от окружения, приходят
из типизированного `AppSettings` (см. `config/env.py`). Разделения на
base/local/prod-модули нет намеренно — окружения отличаются только переменными.
"""

import dj_database_url

from config.env import get_app_settings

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
    # local
    "apps.common",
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
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}
# Размеры страниц читает собственный класс пагинации (а не глобальный PAGE_SIZE DRF),
# чтобы клиент мог менять размер страницы в разумных пределах.
API_PAGE_SIZE = env.api_page_size
API_MAX_PAGE_SIZE = env.api_max_page_size

SPECTACULAR_SETTINGS = {
    "TITLE": "Orders Analytics API",
    "DESCRIPTION": "Импорт истории заказов из XLSX, чтение данных и сводная аналитика.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
}

# ------------------------------------------------------------------ Celery
CELERY_BROKER_URL = str(env.celery_broker_url)
CELERY_TASK_ALWAYS_EAGER = env.celery_task_always_eager
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_TASK_ACKS_LATE = (
    True  # задача подтверждается после выполнения: при падении воркера не теряется
)
CELERY_WORKER_PREFETCH_MULTIPLIER = 1  # тяжёлые задачи: не набирать очередь на один воркер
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
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
