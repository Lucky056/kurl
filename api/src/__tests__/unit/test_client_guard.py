"""
Tests for api.middleware.client_guard -- known-client check on quota-spending
endpoints, active only when APP_CLIENT_TOKEN is set.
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

from api.middleware.client_guard import check_client  # noqa: E402

_TOKEN = "client-token"
_API_KEY = "admin-key"


def _check(headers=None, path="/api/kurl", token=_TOKEN, api_key=_API_KEY):
    class _Request:
        pass

    _Request.headers = headers or {}
    return check_client(_Request(), path, token, api_key)


@pytest.mark.parametrize("token", [None, ""])
def test_open_when_token_unset(token):
    assert _check(token=token) is None


def test_other_paths_are_not_guarded():
    assert _check(path="/api/events") is None


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://kurl.fromlost.com"},
        {"X-Client-Token": _TOKEN},
        {"X-API-Key": _API_KEY},
    ],
)
def test_known_clients_pass(headers):
    assert _check(headers) is None


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"User-Agent": "okhttp/4.12.0"},
        {"Origin": "https://example.com"},
        {"Origin": "https://kurl.fromlost.com.example.com"},
        {"Origin": "null"},
        {"X-Client-Token": "wrong"},
        {"X-Client-Token": "caf\u00e9"},
        {"X-API-Key": "wrong"},
        {"Authorization": f"Bearer {_TOKEN}"},
    ],
)
def test_unknown_clients_are_rejected(headers):
    blocked = _check(headers)
    assert blocked.status == 401
    assert json.loads(blocked.body)["code"] == "CLIENT_NOT_ALLOWED"


def test_api_key_header_is_rejected_when_no_key_is_configured():
    assert _check({"X-API-Key": ""}, api_key=None).status == 401
