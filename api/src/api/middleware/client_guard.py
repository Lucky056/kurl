"""
Client Guard Middleware
Restricts quota-spending endpoints to known clients when APP_CLIENT_TOKEN is
set. Unset leaves them public (local dev, open self-hosted instances).
"""

import hmac

from app.constants import ALLOWED_ORIGINS, QUOTA_PATHS
from utils.http.response import json_error


def _matches(value: str | None, expected: str | None) -> bool:
    # Bytes, since compare_digest raises on non-ASCII strings.
    return bool(value and expected) and hmac.compare_digest(value.strip().encode(), expected.encode())


def check_client(request, path: str, client_token: str | None, api_key: str | None):
    if path not in QUOTA_PATHS or not client_token:
        return None

    headers = request.headers
    if (
        headers.get("Origin") in ALLOWED_ORIGINS
        or _matches(headers.get("X-Client-Token"), client_token)
        or _matches(headers.get("X-API-Key"), api_key)
    ):
        return None

    return json_error(
        "This instance only serves its own apps. Self-host kurl to use the API.", 401, code="CLIENT_NOT_ALLOWED"
    )
