"""
Tests for api.controllers.oauth.google_auth_controller -- Sign in with YouTube,
both anonymous (find-or-create) and linked (an existing session) modes.
"""

from unittest.mock import AsyncMock, patch

import pytest

from api.controllers.oauth import google_auth_controller
from utils.auth.oauth_state import create_oauth_state

_HANDOFF = "browser-handoff"


def _completion(state, **overrides):
    return {"code": "a-code", "state": state, "handoff": _HANDOFF, **overrides}


def _configured_settings(mock_settings):
    mock_settings.GOOGLE_CLIENT_ID = "client-id"
    mock_settings.GOOGLE_CLIENT_SECRET = "client-secret"
    mock_settings.GOOGLE_REDIRECT_URI = "https://kurl-api.fromlost.com/api/auth/google/callback"
    mock_settings.GOOGLE_APP_REDIRECT_URL = "https://kurl.fromlost.com/settings"
    mock_settings.SESSION_SECRET = "test-secret"


def _fetch_one_stub(by_google_user_id=None, by_email=None):
    async def _stub(db, sql, *params):
        if "google_user_id" in sql:
            return by_google_user_id
        if "WHERE email" in sql:
            return by_email
        if "WHERE uid" in sql:
            return {"uid": params[0], "session_version": 0}
        return None

    return _stub


class TestIsConfigured:
    def test_false_when_redirect_uri_missing(self):
        with patch("api.controllers.oauth.oauth_signin.settings") as mock_settings:
            mock_settings.GOOGLE_CLIENT_ID = "client-id"
            mock_settings.GOOGLE_CLIENT_SECRET = "client-secret"
            mock_settings.GOOGLE_REDIRECT_URI = None
            assert google_auth_controller.is_configured() is False

    def test_true_when_all_present(self):
        with patch("api.controllers.oauth.oauth_signin.settings") as mock_settings:
            _configured_settings(mock_settings)
            assert google_auth_controller.is_configured() is True


class TestBuildAuthorizeUrl:
    def test_returns_none_when_not_configured(self):
        with patch("api.controllers.oauth.oauth_signin.settings") as mock_settings:
            mock_settings.GOOGLE_CLIENT_ID = None
            mock_settings.GOOGLE_CLIENT_SECRET = None
            mock_settings.GOOGLE_REDIRECT_URI = None
            assert google_auth_controller.build_authorize_url(None, _HANDOFF) is None

    def test_returns_url_without_state_subject_when_anonymous(self):
        with patch("api.controllers.oauth.oauth_signin.settings") as mock_settings:
            _configured_settings(mock_settings)
            url = google_auth_controller.build_authorize_url(None, _HANDOFF)
        assert url is not None
        assert url.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
        assert "client_id=client-id" in url
        assert "state=" in url

    def test_returns_url_when_linking_an_existing_session(self):
        with patch("api.controllers.oauth.oauth_signin.settings") as mock_settings:
            _configured_settings(mock_settings)
            url = google_auth_controller.build_authorize_url("USR_X", _HANDOFF)
        assert url is not None
        assert "state=" in url


class TestSignIn:
    def test_redirect_carries_the_code_but_no_session(self):
        with patch("api.controllers.oauth.oauth_signin.settings") as mock_settings:
            _configured_settings(mock_settings)
            url = google_auth_controller.callback_redirect(code="a/code&x", state="a-state", error=None)
        assert url == "https://kurl.fromlost.com/settings?google=pending&code=a%2Fcode%26x&state=a-state"

    @pytest.mark.parametrize("code, error, status", [("a-code", None, "pending"), (None, "access_denied", "error")])
    def test_mobile_sign_in_returns_to_the_app(self, code, error, status):
        with patch("api.controllers.oauth.oauth_signin.settings") as mock_settings:
            _configured_settings(mock_settings)
            state = create_oauth_state("test-secret", _HANDOFF, native=True)
            url = google_auth_controller.callback_redirect(code=code, state=state, error=error)
        assert url.startswith(f"kurl://settings?google={status}")

    @pytest.mark.parametrize("handoff", ["another-browser", "", None])
    @pytest.mark.parametrize("user_uid", [None, "USR_LINKED"])
    async def test_only_the_starting_browser_can_finish(self, user_uid, handoff):
        exchange_mock = AsyncMock()
        with patch("api.controllers.oauth.oauth_signin.settings") as mock_settings, patch(
            "api.controllers.oauth.google_auth_controller.google_oauth_client.exchange_code", exchange_mock
        ):
            _configured_settings(mock_settings)
            state = create_oauth_state("test-secret", _HANDOFF, user_uid=user_uid)
            result = await google_auth_controller.complete_signin(object(), _completion(state, handoff=handoff))
        assert result["code"] == "SIGN_IN_FAILED"
        exchange_mock.assert_not_awaited()

    def test_redirects_with_error_when_code_or_state_missing(self):
        with patch("api.controllers.oauth.oauth_signin.settings") as mock_settings:
            _configured_settings(mock_settings)
            url = google_auth_controller.callback_redirect(code=None, state=None, error=None)
        assert url == "https://kurl.fromlost.com/settings?google=error"

    def test_redirects_with_error_when_google_reports_one(self):
        with patch("api.controllers.oauth.oauth_signin.settings") as mock_settings:
            _configured_settings(mock_settings)
            url = google_auth_controller.callback_redirect(code=None, state=None, error="access_denied")
        assert url == "https://kurl.fromlost.com/settings?google=error"

    async def test_fails_when_state_invalid(self):
        with patch("api.controllers.oauth.oauth_signin.settings") as mock_settings:
            _configured_settings(mock_settings)
            result = await google_auth_controller.complete_signin(object(), _completion("garbage"))
        assert result["code"] == "SIGN_IN_FAILED"

    async def test_fails_when_token_exchange_fails(self):
        with patch("api.controllers.oauth.oauth_signin.settings") as mock_settings:
            _configured_settings(mock_settings)
            state = create_oauth_state("test-secret", _HANDOFF)
            with patch(
                "api.controllers.oauth.google_auth_controller.google_oauth_client.exchange_code",
                AsyncMock(side_effect=RuntimeError("google unavailable")),
            ):
                result = await google_auth_controller.complete_signin(object(), _completion(state))
        assert result["code"] == "SIGN_IN_FAILED"

    async def test_links_to_existing_session_when_state_carries_a_subject(self):
        """Linked mode -- the state came from an already-signed-in session,
        so the callback must use that user_uid rather than resolving one."""
        execute_mock = AsyncMock()
        with patch("api.controllers.oauth.oauth_signin.settings") as mock_settings:
            _configured_settings(mock_settings)
            state = create_oauth_state("test-secret", _HANDOFF, user_uid="USR_LINKED")
            with patch(
                "api.controllers.oauth.google_auth_controller.google_oauth_client.exchange_code",
                AsyncMock(return_value={"access_token": "at", "refresh_token": "rt", "expires_in": 3600}),
            ), patch(
                "api.controllers.oauth.google_auth_controller.google_oauth_client.fetch_profile",
                AsyncMock(return_value={"sub": "google_uid", "name": "Jane"}),
            ), patch("api.controllers.oauth.oauth_signin.execute", execute_mock):
                result = await google_auth_controller.complete_signin(object(), _completion(state))
        # Already had a session -- no new token minted or handed back.
        assert result["data"] == {}
        execute_mock.assert_awaited_once()
        args = execute_mock.await_args.args
        assert args[-7] == "USR_LINKED"

    async def test_signs_in_to_an_existing_account_already_linked_by_google_id(self):
        execute_mock = AsyncMock()
        with patch("api.controllers.oauth.oauth_signin.settings") as mock_settings:
            _configured_settings(mock_settings)
            state = create_oauth_state("test-secret", _HANDOFF)
            with patch(
                "api.controllers.oauth.google_auth_controller.google_oauth_client.exchange_code",
                AsyncMock(return_value={"access_token": "at", "refresh_token": "rt", "expires_in": 3600}),
            ), patch(
                "api.controllers.oauth.google_auth_controller.google_oauth_client.fetch_profile",
                AsyncMock(return_value={"sub": "google_uid", "name": "Jane"}),
            ), patch(
                "api.controllers.oauth.oauth_signin.fetch_one",
                _fetch_one_stub(by_google_user_id={"user_uid": "USR_EXISTING"}),
            ), patch("api.controllers.oauth.oauth_signin.execute", execute_mock):
                result = await google_auth_controller.complete_signin(object(), _completion(state))
        assert result["data"]["token"]
        args = execute_mock.await_args.args
        assert args[-7] == "USR_EXISTING"

    async def test_signs_in_to_an_existing_account_matched_by_email(self):
        execute_mock = AsyncMock()
        with patch("api.controllers.oauth.oauth_signin.settings") as mock_settings:
            _configured_settings(mock_settings)
            state = create_oauth_state("test-secret", _HANDOFF)
            with patch(
                "api.controllers.oauth.google_auth_controller.google_oauth_client.exchange_code",
                AsyncMock(return_value={"access_token": "at", "refresh_token": "rt", "expires_in": 3600}),
            ), patch(
                "api.controllers.oauth.google_auth_controller.google_oauth_client.fetch_profile",
                AsyncMock(return_value={"sub": "google_uid", "name": "Jane", "email": "jane@b.com", "email_verified": True}),
            ), patch(
                "api.controllers.oauth.oauth_signin.fetch_one",
                _fetch_one_stub(by_email={"uid": "USR_BY_EMAIL", "email_verified_at": "2026-01-01"}),
            ), patch("api.controllers.oauth.oauth_signin.execute", execute_mock):
                result = await google_auth_controller.complete_signin(object(), _completion(state))
        assert result["data"]["token"]
        args = execute_mock.await_args.args
        assert args[-7] == "USR_BY_EMAIL"

    @pytest.mark.parametrize("provider_verified, verified_at", [(True, None), (False, "2026-01-01"), (None, "2026-01-01")])
    async def test_unproven_email_match_gets_a_separate_account(self, provider_verified, verified_at):
        execute_mock = AsyncMock()
        with patch("api.controllers.oauth.oauth_signin.settings") as mock_settings:
            _configured_settings(mock_settings)
            state = create_oauth_state("test-secret", _HANDOFF)
            with patch(
                "api.controllers.oauth.google_auth_controller.google_oauth_client.exchange_code",
                AsyncMock(return_value={"access_token": "at", "refresh_token": "rt", "expires_in": 3600}),
            ), patch(
                "api.controllers.oauth.google_auth_controller.google_oauth_client.fetch_profile",
                AsyncMock(return_value={"sub": "google_uid", "name": "Jane", "email": "jane@b.com", "email_verified": provider_verified}),
            ), patch(
                "api.controllers.oauth.oauth_signin.fetch_one",
                _fetch_one_stub(by_email={"uid": "USR_BY_EMAIL", "email_verified_at": verified_at}),
            ), patch(
                "api.controllers.oauth.oauth_signin.unique_username", AsyncMock(return_value="brave-otter")
            ), patch("api.controllers.oauth.oauth_signin.execute", execute_mock):
                result = await google_auth_controller.complete_signin(object(), _completion(state))
        assert result["data"]["token"]
        # New row leaves the taken address alone, and the link goes to the new account.
        assert execute_mock.await_args_list[0].args[-3:] == (None, "brave-otter", None)
        assert execute_mock.await_args.args[-7] != "USR_BY_EMAIL"

    async def test_creates_a_new_account_when_no_match_found(self):
        execute_mock = AsyncMock()
        with patch("api.controllers.oauth.oauth_signin.settings") as mock_settings:
            _configured_settings(mock_settings)
            state = create_oauth_state("test-secret", _HANDOFF)
            with patch(
                "api.controllers.oauth.google_auth_controller.google_oauth_client.exchange_code",
                AsyncMock(return_value={"access_token": "at", "refresh_token": "rt", "expires_in": 3600}),
            ), patch(
                "api.controllers.oauth.google_auth_controller.google_oauth_client.fetch_profile",
                AsyncMock(return_value={"sub": "google_uid", "name": "Jane", "email": "jane@b.com"}),
            ), patch(
                "api.controllers.oauth.oauth_signin.fetch_one", _fetch_one_stub()
            ), patch(
                "api.controllers.oauth.oauth_signin.unique_username", AsyncMock(return_value="brave-otter")
            ), patch("api.controllers.oauth.oauth_signin.execute", execute_mock):
                result = await google_auth_controller.complete_signin(object(), _completion(state))
        assert result["data"]["token"]
        # First execute call creates the user row, second upserts the Google link.
        assert execute_mock.await_count == 2
        create_user_args = execute_mock.await_args_list[0].args
        assert create_user_args[-3:] == ("jane@b.com", "brave-otter", None)


class TestGetLinkedAccount:
    async def test_returns_connected_false_when_not_linked(self):
        with patch("api.controllers.oauth.oauth_signin.fetch_one", AsyncMock(return_value=None)):
            result = await google_auth_controller.get_linked_account(db=object(), user_uid="USR_X")
        assert result == {"connected": False}

    async def test_returns_identity_when_linked(self):
        row = {"google_user_id": "google_uid", "display_name": "Jane"}
        with patch("api.controllers.oauth.oauth_signin.fetch_one", AsyncMock(return_value=row)):
            result = await google_auth_controller.get_linked_account(db=object(), user_uid="USR_X")
        assert result == {"connected": True, "googleUserId": "google_uid", "displayName": "Jane"}


class TestDisconnect:
    async def test_deletes_the_linked_account(self):
        execute_mock = AsyncMock()
        with patch("api.controllers.oauth.oauth_signin.execute", execute_mock):
            await google_auth_controller.disconnect(db=object(), user_uid="USR_X")
        execute_mock.assert_awaited_once()
