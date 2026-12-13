"""
Tests for api.middleware.session_auth -- per-user Bearer token verification,
separate from the shared admin API key checked by middleware.auth.
"""

import sys
from types import ModuleType
from unittest.mock import AsyncMock, patch

import pytest


class _StubResponse:
    def __init__(self, body=None, status=200, headers=None):
        self.body = body
        self.status = status
        self.headers = headers or {}


# `workers` only exists inside the Pyodide/Workers runtime. response.py
# imports it for json_error's Response wrapper -- stub it before import.
_stub = ModuleType("workers")
_stub.Response = _StubResponse
sys.modules.setdefault("workers", _stub)

from api.middleware.session_auth import get_session_user_uid, require_session, with_session  # noqa: E402
from utils.auth.jwt_token import sign  # noqa: E402
from utils.auth.session import create_session_token  # noqa: E402

_USER = {"uid": "USR_X", "session_version": 1}


@pytest.fixture(autouse=True)
def stored_user():
    """The account row as the database has it now."""
    with patch("api.middleware.session_auth.fetch_one", AsyncMock(return_value=dict(_USER))) as mock:
        yield mock


def _req(auth_header: str | None = None):
    class _Request:
        headers = {"Authorization": auth_header} if auth_header else {}

    return _Request()


class TestGetSessionUserUid:
    async def test_valid_token_returns_the_uid(self):
        with patch("api.middleware.session_auth.settings") as mock_settings:
            mock_settings.SESSION_SECRET = "test-secret"
            token = create_session_token(_USER, "test-secret")
            assert await get_session_user_uid(object(), _req(f"Bearer {token}")) == "USR_X"

    async def test_missing_header_returns_none(self):
        with patch("api.middleware.session_auth.settings") as mock_settings:
            mock_settings.SESSION_SECRET = "test-secret"
            assert await get_session_user_uid(object(), _req()) is None

    async def test_invalid_token_returns_none(self):
        with patch("api.middleware.session_auth.settings") as mock_settings:
            mock_settings.SESSION_SECRET = "test-secret"
            assert await get_session_user_uid(object(), _req("Bearer not-a-real-token")) is None

    async def test_no_session_secret_configured_returns_none(self):
        """Never crash -- treat as anonymous if the secret isn't set up yet."""
        with patch("api.middleware.session_auth.settings") as mock_settings:
            mock_settings.SESSION_SECRET = None
            token = create_session_token(_USER, "test-secret")
            assert await get_session_user_uid(object(), _req(f"Bearer {token}")) is None

    @pytest.mark.parametrize("row", [None, {"uid": "USR_X", "session_version": 2}, {"uid": "USR_X"}])
    async def test_revoked_or_deleted_account_returns_none(self, stored_user, row):
        stored_user.return_value = row
        with patch("api.middleware.session_auth.settings") as mock_settings:
            mock_settings.SESSION_SECRET = "test-secret"
            token = create_session_token(_USER, "test-secret")
            assert await get_session_user_uid(object(), _req(f"Bearer {token}")) is None

    async def test_session_from_before_versions_existed_still_works(self, stored_user):
        stored_user.return_value = {"uid": "USR_X", "session_version": 0}
        with patch("api.middleware.session_auth.settings") as mock_settings:
            mock_settings.SESSION_SECRET = "test-secret"
            token = sign({"sub": "USR_X"}, "test-secret", 60)
            assert await get_session_user_uid(object(), _req(f"Bearer {token}")) == "USR_X"


class TestRequireSession:
    async def test_valid_token_returns_uid_and_no_error(self):
        with patch("api.middleware.session_auth.settings") as mock_settings:
            mock_settings.SESSION_SECRET = "test-secret"
            token = create_session_token(_USER, "test-secret")
            user_uid, error = await require_session(object(), _req(f"Bearer {token}"))
        assert user_uid == "USR_X"
        assert error is None

    async def test_missing_token_returns_401(self):
        with patch("api.middleware.session_auth.settings") as mock_settings:
            mock_settings.SESSION_SECRET = "test-secret"
            user_uid, error = await require_session(object(), _req())
        assert user_uid is None
        assert error is not None
        assert error.status == 401


class TestWithSession:
    async def test_injects_user_uid_and_forwards_extra_args(self):
        @with_session
        async def handler(db, request, user_uid, uid):
            return db, user_uid, uid

        with patch("api.middleware.session_auth.settings") as mock_settings:
            mock_settings.SESSION_SECRET = "test-secret"
            token = create_session_token(_USER, "test-secret")
            result = await handler("db", _req(f"Bearer {token}"), "KRL_1")
        assert result == ("db", "USR_X", "KRL_1")

    async def test_short_circuits_with_401_when_signed_out(self):
        @with_session
        async def handler(db, request, user_uid):
            raise AssertionError("should not be called without a session")

        with patch("api.middleware.session_auth.settings") as mock_settings:
            mock_settings.SESSION_SECRET = "test-secret"
            result = await handler("db", _req())
        assert result.status == 401
