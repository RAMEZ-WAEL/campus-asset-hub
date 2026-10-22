from drf_spectacular.extensions import OpenApiAuthenticationExtension


class CsrfSessionAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = "apps.accounts.authentication.CsrfSessionAuthentication"
    name = "sessionCookie"

    def get_security_definition(self, auto_schema):
        return {
            "type": "apiKey",
            "in": "cookie",
            "name": "cah_session",
            "description": "Django session cookie. Unsafe methods also need the X-CSRFToken header "
            "(value of the cah_csrftoken cookie, obtained from GET /api/v1/auth/csrf/).",
        }
