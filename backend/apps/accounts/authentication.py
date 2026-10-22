from rest_framework.authentication import SessionAuthentication


class CsrfSessionAuthentication(SessionAuthentication):
    """Session authentication that always enforces CSRF for unsafe methods."""

    def authenticate_header(self, request):
        # Returning a value makes DRF answer 401 (not 403) for anonymous requests,
        # which lets the SPA distinguish "log in again" from "not allowed".
        return 'Session realm="api"'
