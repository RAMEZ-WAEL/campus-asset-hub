from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import SECRET_KEY, env_bool

DEBUG = False

# Values that appear in .env.example or dev settings must never reach production.
_PLACEHOLDER_MARKERS = ("replace-with", "change-me", "insecure", "dev-only", "test-only", "ci-only")
MIDDLEWARE = [MIDDLEWARE[0], "whitenoise.middleware.WhiteNoiseMiddleware", *MIDDLEWARE[1:]]  # noqa: F405
if not SECRET_KEY or len(SECRET_KEY) < 40 or any(m in SECRET_KEY.lower() for m in _PLACEHOLDER_MARKERS):
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set to a random value of at least 40 characters.")
_db_password = DATABASES["default"]["PASSWORD"] or ""  # noqa: F405
if len(_db_password) < 12 or any(m in _db_password.lower() for m in _PLACEHOLDER_MARKERS):
    raise ImproperlyConfigured("POSTGRES_PASSWORD must be set to a strong value (12+ characters, not the example).")

SESSION_COOKIE_SECURE = env_bool("DJANGO_SECURE_COOKIES", True)
CSRF_COOKIE_SECURE = env_bool("DJANGO_SECURE_COOKIES", True)
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_HSTS_SECONDS = int(env("DJANGO_HSTS_SECONDS", "31536000") or 0)  # noqa: F405
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = False
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
# HSTS preload is a long-term commitment for the whole domain; operators opt in deliberately.
SILENCED_SYSTEM_CHECKS = ["security.W021"]
