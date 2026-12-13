"""
Session tokens
JWT for user sessions. Each carries the account's session_version, so raising
that number revokes every token issued before it. Signed with SESSION_SECRET,
a dedicated secret separate from KURL_API_KEY (the admin/API key).
"""

from utils.auth.jwt_token import sign, verify

_EXPIRY_SECONDS = 60 * 60 * 24 * 30  # 30 days


def session_version(user: dict) -> int:
    return user.get("session_version") or 0


def create_session_token(user: dict, secret: str) -> str:
    return sign({"sub": user["uid"], "sv": session_version(user)}, secret, _EXPIRY_SECONDS)


def verify_session_token(token: str, secret: str) -> tuple[str, int] | None:
    """Returns (user_uid, session_version) if signature/expiry valid, else None.
    Tokens from before versions existed count as version 0."""
    payload = verify(token, secret)
    if not payload or not payload.get("sub"):
        return None
    return payload["sub"], payload.get("sv", 0)
