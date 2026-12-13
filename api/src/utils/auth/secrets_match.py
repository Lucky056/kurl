"""Constant-time comparison for shared secrets sent in request headers."""

import hmac


def secrets_match(value: str | None, expected: str | None) -> bool:
    """False when either side is empty, so an unset secret never matches."""
    if not value or not expected:
        return False
    # Bytes, since compare_digest raises on non-ASCII strings.
    return hmac.compare_digest(value.strip().encode(), expected.encode())
