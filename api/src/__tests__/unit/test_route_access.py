"""
Tests for who can call each route. Every entry in the router must be listed
here, so a new route cannot ship without its access being decided.
"""

import json
import sys
from types import ModuleType

import pytest


class _StubResponse:
    """Stand-in for workers.Response -- captures body/status like the real one."""

    def __init__(self, body=None, status=200, headers=None):
        self.body = body
        self.status = status
        self.headers = headers or {}


# `workers` only exists inside the Pyodide/Workers runtime -- stub it before import.
_stub = ModuleType("workers")
_stub.Response = _StubResponse
sys.modules.setdefault("workers", _stub)

from api import router  # noqa: E402
from api.middleware.auth import authenticate  # noqa: E402
from utils.auth.email_verification import create_verification_token  # noqa: E402
from utils.auth.oauth_state import create_oauth_state  # noqa: E402
from utils.auth.password_reset import create_reset_token  # noqa: E402

_ADMIN_KEY = "admin-key"
_SIGNING_KEY = "test-signing-key"

_ADMIN = {
    ("GET", "/api/readyz"),
    ("GET", "/api/events/summary"),
    ("GET", "/api/events/approx-pairs"),
}
_SESSION = {
    ("POST", "/api/auth/resend-verification"),
    ("POST", "/api/auth/logout-all"),
    ("GET", "/api/auth/profile"),
    ("PATCH", "/api/auth/profile"),
    ("GET", "/api/auth/spotify"),
    ("DELETE", "/api/auth/spotify"),
    ("GET", "/api/auth/soundcloud"),
    ("DELETE", "/api/auth/soundcloud"),
    ("GET", "/api/auth/google"),
    ("DELETE", "/api/auth/google"),
    ("GET", "/api/kurls"),
    ("DELETE", "/api/kurls/:uid"),
    ("GET", "/api/friends"),
    ("POST", "/api/friends"),
    ("POST", "/api/friends/:uid/accept"),
    ("DELETE", "/api/friends/:uid"),
    ("GET", "/api/messages"),
    ("POST", "/api/messages"),
    ("GET", "/api/messages/:uid"),
    ("POST", "/api/messages/:uid/read"),
    ("DELETE", "/api/messages/:uid"),
}
_PUBLIC = {
    ("GET", "/"),
    ("GET", "/api"),
    ("GET", "/api/info"),
    ("GET", "/api/healthz"),
    ("POST", "/api/kurl"),
    ("POST", "/api/events"),
    ("POST", "/api/auth/signup"),
    ("POST", "/api/auth/login"),
    ("POST", "/api/auth/forgot-password"),
    ("POST", "/api/auth/reset-password"),
    ("POST", "/api/auth/verify-email"),
    ("GET", "/api/auth/spotify/start"),
    ("GET", "/api/auth/spotify/callback"),
    ("POST", "/api/auth/spotify/callback"),
    ("GET", "/api/auth/soundcloud/start"),
    ("GET", "/api/auth/soundcloud/callback"),
    ("POST", "/api/auth/soundcloud/callback"),
    ("GET", "/api/auth/google/start"),
    ("GET", "/api/auth/google/callback"),
    ("POST", "/api/auth/google/callback"),
}

_NO_KEY = {}
_WRONG_KEY = {"X-API-Key": "wrong"}
_RIGHT_KEY = {"X-API-Key": _ADMIN_KEY}
_RIGHT_BEARER = {"Authorization": f"Bearer {_ADMIN_KEY}"}


class _Request:
    def __init__(self, headers):
        self.headers = headers


class _UntouchableDb:
    """Fails the test if a rejected request gets as far as the database."""

    def prepare(self, sql):
        raise AssertionError(f"database reached: {sql}")


def _path(pattern):
    return pattern.replace(":uid", "X_123")


def _authenticate(pattern, headers, api_key=_ADMIN_KEY):
    return authenticate(_Request(headers), _path(pattern), api_key)


def test_every_route_is_listed():
    registered = {(method, re_to_pattern(regex)) for method, regex, _ in router._routes}
    assert registered == _ADMIN | _SESSION | _PUBLIC


def re_to_pattern(regex):
    return regex.pattern.removeprefix("^").removesuffix("$").replace("(?P<uid>[^/]+)", ":uid")


@pytest.mark.parametrize("method, pattern", sorted(_ADMIN))
class TestAdminRoutes:
    @pytest.mark.parametrize(
        "headers, code", [(_NO_KEY, "AUTH_REQUIRED"), (_WRONG_KEY, "AUTH_INVALID")]
    )
    def test_rejects_missing_and_wrong_key(self, method, pattern, headers, code):
        blocked = _authenticate(pattern, headers)
        assert blocked.status == 401
        assert json.loads(blocked.body)["code"] == code

    @pytest.mark.parametrize("headers", [_RIGHT_KEY, _RIGHT_BEARER])
    def test_accepts_admin_key(self, method, pattern, headers):
        assert _authenticate(pattern, headers) is None

    @pytest.mark.parametrize("api_key", [None, ""])
    @pytest.mark.parametrize("headers", [_NO_KEY, _WRONG_KEY, _RIGHT_KEY, {"X-API-Key": ""}])
    def test_unset_key_rejects_everyone(self, method, pattern, headers, api_key):
        assert _authenticate(pattern, headers, api_key).status == 401


@pytest.mark.parametrize("method, pattern", sorted(_SESSION))
class TestSessionRoutes:
    @pytest.fixture(autouse=True)
    def _session_signing(self, monkeypatch):
        monkeypatch.setenv("SESSION_SECRET", _SIGNING_KEY)

    def test_session_is_not_mistaken_for_an_admin_key(self, method, pattern):
        assert _authenticate(pattern, {"Authorization": "Bearer a-session"}) is None

    @pytest.mark.parametrize("headers", [_NO_KEY, _WRONG_KEY, _RIGHT_KEY, _RIGHT_BEARER])
    async def test_admin_key_is_not_a_session(self, method, pattern, headers):
        response = await router.resolve(_UntouchableDb(), method, _path(pattern), _Request(headers))
        assert response.status == 401

    @pytest.mark.parametrize(
        "token",
        [
            create_verification_token("USR_A", _SIGNING_KEY),
            create_reset_token("USR_A", None, _SIGNING_KEY),
            create_oauth_state(_SIGNING_KEY, "handoff", "USR_A"),
        ],
        ids=["verification", "reset", "oauth-state"],
    )
    async def test_other_tokens_are_not_sessions(self, method, pattern, token):
        request = _Request({"Authorization": f"Bearer {token}"})
        response = await router.resolve(_UntouchableDb(), method, _path(pattern), request)
        assert response.status == 401


@pytest.mark.parametrize("api_key", [_ADMIN_KEY, None])
@pytest.mark.parametrize("headers", [_NO_KEY, _WRONG_KEY, _RIGHT_KEY])
@pytest.mark.parametrize("method, pattern", sorted(_PUBLIC))
def test_public_routes_need_no_key(method, pattern, headers, api_key):
    assert _authenticate(pattern, headers, api_key) is None


def test_unknown_path_is_closed():
    assert _authenticate("/api/not-a-route", _NO_KEY).status == 401
