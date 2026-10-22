# 0002 Session cookies + CSRF instead of JWT

**Context.** The SPA is served same-origin (Vite proxy in development, reverse proxy in production).
**Decision.** Django sessions (`HttpOnly`, `SameSite=Lax`, `Secure` in prod) with DRF `SessionAuthentication` enforcing CSRF via the `X-CSRFToken` header. Login is CSRF-protected and throttled. CORS is disabled by default.
**Consequences.** No tokens in JavaScript-accessible storage; server-side logout and session expiry. Cross-origin API clients would need explicit CORS + trusted-origin configuration.
