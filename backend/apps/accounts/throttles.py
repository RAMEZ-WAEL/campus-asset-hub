"""Login throttling.

Two independent limits apply to ``POST /auth/login/``:

* ``login``: attempts per client address. Behind proxies, set
  ``DJANGO_NUM_PROXIES`` so DRF uses the address the trusted proxy appended
  to X-Forwarded-For, rather than the proxy's own IP (which would put every
  user in one bucket) or a client-supplied value (which could be forged).
* ``login_user``: attempts per target username, so a single account can't
  be brute-forced from many addresses. The username is hashed in the cache key.
"""

import hashlib

from rest_framework.throttling import ScopedRateThrottle, SimpleRateThrottle, UserRateThrottle


class LoginClientThrottle(ScopedRateThrottle):
    scope_attr = "throttle_scope"


class LoginUsernameThrottle(SimpleRateThrottle):
    scope = "login_user"

    def get_cache_key(self, request, view):
        # The body may be any JSON value; the serializer rejects it after throttling.
        data = getattr(request, "data", None)
        username = str(data.get("username", "")).strip().lower() if isinstance(data, dict) else ""
        if not username:
            return None
        digest = hashlib.sha256(username.encode()).hexdigest()[:32]
        return self.cache_format % {"scope": self.scope, "ident": digest}


class PasswordChangeThrottle(UserRateThrottle):
    """Password changes per authenticated user (not per shared campus IP)."""

    scope = "password"
