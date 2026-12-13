"""
JWT Tokens
Shared HS256 sign/verify for the app's stateless tokens (sessions, OAuth
state, password-reset and email-verification links).
"""

import time

import jwt

_ALGORITHM = "HS256"


def sign(claims: dict, secret: str, ttl_seconds: int, purpose: str | None = None) -> str:
    """Session tokens carry no purpose, every other kind names its own."""
    issued_at = int(time.time())
    payload = {**claims, "iat": issued_at, "exp": issued_at + ttl_seconds}
    if purpose:
        payload["purpose"] = purpose
    return jwt.encode(payload, secret, algorithm=_ALGORITHM)


def verify(token: str, secret: str, purpose: str | None = None) -> dict | None:
    """None unless the token was signed for this exact purpose."""
    try:
        payload = jwt.decode(token, secret, algorithms=[_ALGORITHM])
    except jwt.PyJWTError:
        return None
    return payload if payload.get("purpose") == purpose else None
