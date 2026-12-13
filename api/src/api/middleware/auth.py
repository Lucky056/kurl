"""
Auth Middleware
API key validation for protected endpoints.
"""

from utils.auth.secrets_match import secrets_match
from utils.http.response import json_error

PUBLIC_PATHS = {
    "/",
    "/api",
    "/api/info",
    "/api/healthz",
    "/api/kurl",
    "/api/events",
    "/api/auth/signup",
    "/api/auth/login",
    "/api/auth/forgot-password",
    "/api/auth/reset-password",
    "/api/auth/verify-email",
    "/api/auth/resend-verification",
    "/api/auth/profile",
    "/api/kurls",
    "/api/auth/spotify",
    "/api/auth/spotify/start",
    "/api/auth/spotify/callback",
    "/api/auth/soundcloud",
    "/api/auth/soundcloud/start",
    "/api/auth/soundcloud/callback",
    "/api/auth/google",
    "/api/auth/google/start",
    "/api/auth/google/callback",
}

# Static-asset prefixes served by the Worker's [assets] handler.
PUBLIC_PREFIXES = ("/admin", "/static", "/favicon")

# Dynamic session-gated routes (e.g. DELETE /api/kurls/<uid>) that can't be
# listed in PUBLIC_PATHS as an exact string.
SESSION_GATED_PREFIXES = ("/api/kurls/", "/api/friends", "/api/messages")


def authenticate(request, path: str, api_key: str | None):
    if (
        path in PUBLIC_PATHS
        or any(path.startswith(p) for p in PUBLIC_PREFIXES)
        or any(path.startswith(p) for p in SESSION_GATED_PREFIXES)
    ):
        return None

    if not api_key:
        return None

    token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()

    if not token:
        token = request.headers.get("X-API-Key", "").strip()

    if not token:
        return json_error("Authentication required.", 401, code="AUTH_REQUIRED")

    if not secrets_match(token, api_key):
        return json_error("Invalid API key.", 401, code="AUTH_INVALID")

    return None
