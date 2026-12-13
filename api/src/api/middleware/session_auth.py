"""
Session Auth Middleware
Verifies a per-user session token (Bearer JWT); separate from the shared
admin API key checked by middleware.auth.
"""

from functools import wraps

from app.config import settings
from db.db import fetch_one
from db.queries import users as user_queries
from utils.auth.session import session_version, verify_session_token
from utils.http.response import json_error


async def get_session_user_uid(db, request) -> str | None:
    """None when signed out, or when the session has since been revoked."""
    if not settings.SESSION_SECRET:
        return None
    token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if not token:
        return None
    session = verify_session_token(token, settings.SESSION_SECRET)
    if not session:
        return None

    user_uid, version = session
    user = await fetch_one(db, user_queries.GET_BY_UID, user_uid)
    return user_uid if user and session_version(user) == version else None


async def require_session(db, request):
    user_uid = await get_session_user_uid(db, request)
    if not user_uid:
        return None, json_error("Login required.", 401, code="AUTH_REQUIRED")
    return user_uid, None


def with_session(fn):
    """Route decorator: injects user_uid as the first arg after (db, request),
    or short-circuits with the 401 response."""

    @wraps(fn)
    async def wrapper(db, request, *args, **kwargs):
        user_uid, error = await require_session(db, request)
        if error:
            return error
        return await fn(db, request, user_uid, *args, **kwargs)

    return wrapper
