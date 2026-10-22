"""Base settings shared by every environment.

Environment-specific modules (dev, test, prod) import from here and override.
All secrets and host-specific values come from environment variables.
"""

import os
from datetime import timedelta
from pathlib import Path

from celery.schedules import crontab

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env(name: str, default: str | None = None) -> str | None:
    return os.environ.get(name, default)


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    raw = os.environ.get(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


SECRET_KEY = env("DJANGO_SECRET_KEY", "")
DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    "corsheaders",
    "apps.common",
    "apps.accounts",
    "apps.organization",
    "apps.assets",
    "apps.reservations",
    "apps.loans",
    "apps.maintenance",
    "apps.audit",
    "apps.transfers",
    "apps.dashboard",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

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

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB", "campus_asset_hub"),
        "USER": env("POSTGRES_USER", "cah"),
        "PASSWORD": env("POSTGRES_PASSWORD", ""),
        "HOST": env("POSTGRES_HOST", "localhost"),
        "PORT": env("POSTGRES_PORT", "5462"),
        "CONN_MAX_AGE": int(env("POSTGRES_CONN_MAX_AGE", "60") or 60),
        "ATOMIC_REQUESTS": False,
    }
}

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = env("DJANGO_TIME_ZONE", "UTC")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Sessions / CSRF: the SPA authenticates with Django sessions + CSRF tokens ---
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = int(env("SESSION_COOKIE_AGE", str(8 * 60 * 60)) or 28800)
SESSION_COOKIE_NAME = "cah_session"
CSRF_COOKIE_NAME = "cah_csrftoken"
CSRF_COOKIE_HTTPONLY = False  # the SPA must read it to send X-CSRFToken
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", "")

# --- CORS: same-origin by default (Vite proxy in dev, reverse proxy in prod) ---
CORS_ALLOWED_ORIGINS = env_list("DJANGO_CORS_ALLOWED_ORIGINS", "")
CORS_ALLOW_CREDENTIALS = bool(CORS_ALLOWED_ORIGINS)

X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["apps.accounts.authentication.CsrfSessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "apps.common.pagination.StandardPagination",
    "DEFAULT_FILTER_BACKENDS": [
        "apps.common.filters.FilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "EXCEPTION_HANDLER": "apps.common.exceptions.api_exception_handler",
    "DEFAULT_THROTTLE_CLASSES": [],
    "DEFAULT_THROTTLE_RATES": {
        # Per client address (a campus NAT can put a whole lab behind one IP).
        "login": env("LOGIN_THROTTLE_RATE", "30/min"),
        # Per target username, from any number of addresses.
        "login_user": env("LOGIN_USER_THROTTLE_RATE", "10/min"),
        "password": env("PASSWORD_THROTTLE_RATE", "10/hour"),
        "import": env("IMPORT_THROTTLE_RATE", "20/hour"),
    },
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
    # Number of trusted reverse proxies in front of Django. 0 = use REMOTE_ADDR and
    # ignore X-Forwarded-For entirely (so clients cannot forge throttle identities).
    "NUM_PROXIES": int(env("DJANGO_NUM_PROXIES", "0") or 0),
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Campus Asset Hub API",
    "DESCRIPTION": "Equipment inventory, reservations, loans, maintenance and audit for university departments.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SERVE_PERMISSIONS": ["rest_framework.permissions.IsAuthenticated"],
    "COMPONENT_SPLIT_REQUEST": True,
    "ENUM_NAME_OVERRIDES": {
        "MembershipRoleEnum": "apps.organization.models.MembershipRole",
        "AssetStatusEnum": "apps.assets.models.AssetStatus",
        "ReservationStatusEnum": "apps.reservations.models.ReservationStatus",
        "LoanStatusEnum": "apps.loans.models.LoanStatus",
        "MaintenanceStatusEnum": "apps.maintenance.models.MaintenanceStatus",
        "MaintenancePriorityEnum": "apps.maintenance.models.MaintenancePriority",
        "ConditionEnum": "apps.loans.models.Condition",
        "ImportStatusEnum": "apps.transfers.models.ImportStatus",
    },
}

REDIS_URL = env("REDIS_URL", "redis://localhost:6392/0")

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
    }
}

CELERY_BROKER_URL = env("CELERY_BROKER_URL", REDIS_URL)
CELERY_RESULT_BACKEND = None
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TIMEZONE = TIME_ZONE
CELERY_BEAT_SCHEDULE = {
    "send-due-reminders": {
        "task": "apps.loans.tasks.send_due_reminders",
        "schedule": crontab(minute=0),
    },
    "process-overdue-loans": {
        "task": "apps.loans.tasks.process_overdue_loans",
        "schedule": crontab(minute=15),
    },
    "complete-elapsed-reservations": {
        "task": "apps.reservations.tasks.expire_stale_reservations",
        "schedule": crontab(minute=30),
    },
}

EMAIL_BACKEND = env("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "Campus Asset Hub <no-reply@campus-asset-hub.local>")

# Domain policy knobs
CAH_DUE_REMINDER_WINDOW = timedelta(hours=int(env("CAH_DUE_REMINDER_HOURS", "24") or 24))
CAH_IMPORT_MAX_BYTES = int(env("CAH_IMPORT_MAX_BYTES", str(2 * 1024 * 1024)) or 2097152)
CAH_IMPORT_MAX_ROWS = int(env("CAH_IMPORT_MAX_ROWS", "5000") or 5000)
CAH_IMPORT_ASYNC_THRESHOLD = int(env("CAH_IMPORT_ASYNC_THRESHOLD", "500") or 500)
CAH_MAX_RESERVATION_DAYS = int(env("CAH_MAX_RESERVATION_DAYS", "30") or 30)
CAH_MAX_LOAN_DAYS = int(env("CAH_MAX_LOAN_DAYS", "120") or 120)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
}
