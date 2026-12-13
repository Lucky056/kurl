"""
OAuth State Token
Short-lived, signed state param for a streaming-platform OAuth roundtrip.
An optional subject (user_uid) means link mode; absent means anonymous
sign-in. An optional PKCE verifier can also be carried for providers that
need one back at token exchange. The handoff is a random value held only by
the browser that started the roundtrip; the state carries its hash. A native
claim sends the return to the mobile app instead of the web app.
"""

import hashlib

from utils.auth.jwt_token import sign, verify
from utils.auth.secrets_match import secrets_match

_EXPIRY_SECONDS = 600  # 10 minutes -- long enough to complete a consent screen
_PURPOSE = "oauth_state"


def _hash(handoff: str) -> str:
    return hashlib.sha256(handoff.encode()).hexdigest()


def create_oauth_state(
    secret: str, handoff: str, user_uid: str | None = None, verifier: str | None = None, native: bool = False
) -> str:
    claims = {"hh": _hash(handoff)}
    if user_uid:
        claims["sub"] = user_uid
    if verifier:
        claims["cv"] = verifier
    if native:
        claims["nat"] = True
    return sign(claims, secret, _EXPIRY_SECONDS, _PURPOSE)


def is_native_state(state: str, secret: str) -> bool:
    payload = verify(state, secret, _PURPOSE)
    return bool(payload and payload.get("nat"))


def verify_oauth_state(state: str, secret: str, handoff: str) -> tuple[bool, str | None, str | None]:
    """Returns (valid, user_uid, verifier). All optional fields are None
    for a valid anonymous, non-PKCE state, and both are None when invalid or
    when the handoff is not the one the state was created with."""
    payload = verify(state, secret, _PURPOSE)
    if payload is None or not secrets_match(_hash(handoff), payload.get("hh")):
        return False, None, None
    return True, payload.get("sub"), payload.get("cv")
