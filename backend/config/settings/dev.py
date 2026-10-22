from .base import *  # noqa: F403
from .base import env

DEBUG = True
SECRET_KEY = env("DJANGO_SECRET_KEY") or "dev-only-insecure-key-change-me"  # noqa: S105
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "backend", "0.0.0.0"]  # noqa: S104 - host header allow-list, not a bind address
CSRF_TRUSTED_ORIGINS = ["http://localhost:5183", "http://127.0.0.1:5183"]
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
