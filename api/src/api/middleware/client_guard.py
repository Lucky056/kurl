"""
Client Guard Middleware
Restricts quota-spending endpoints to known clients when APP_CLIENT_TOKEN is
set. Unset leaves them public (local dev, open self-hosted instances).
"""

from app.constants import ALLOWED_ORIGINS, QUOTA_PATHS
from utils.auth.secrets_match import secrets_match
from utils.http.response import json_error


def check_client(request, path: str, client_token: str | None, api_key: str | None):
    if path not in QUOTA_PATHS or not client_token:
        return None

    headers = request.headers
    if (
        headers.get("Origin") in ALLOWED_ORIGINS
        or secrets_match(headers.get("X-Client-Token"), client_token)
        or secrets_match(headers.get("X-API-Key"), api_key)
    ):
        return None

    return json_error(
        "This instance only serves its own apps. Self-host kurl to use the API.", 401, code="CLIENT_NOT_ALLOWED"
    )
