"""
OAuth Sign-in Engine
Shared authorization_code flow for the streaming-platform sign-ins.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from app.config import settings
from app.constants import NATIVE_APP_REDIRECT_URL
from db.db import execute, fetch_one
from db.queries import users as user_queries
from models.user import to_db_params as to_user_db_params
from utils.api_result import error_result
from utils.auth.kurlname import unique_username
from utils.auth.oauth_redirect import app_redirect
from utils.auth.oauth_state import create_oauth_state, is_native_state, verify_oauth_state
from utils.auth.session import create_session_token
from utils.auth.token_crypto import encrypt_token
from utils.logging import get_logger
from utils.uid import gen_uid

logger = get_logger()


@dataclass(frozen=True)
class OAuthProvider:
    key: str
    label: str
    settings_prefix: str
    client: Any
    queries: Any
    to_db_params: Callable
    public_account: Callable
    profile_id_key: str
    display_name_keys: tuple[str, ...]
    uses_pkce: bool = False
    has_email: bool = True

    def _setting(self, suffix: str):
        return getattr(settings, f"{self.settings_prefix}_{suffix}")

    def redirect(self, status: str, native: bool, **params: str) -> str:
        base_url = NATIVE_APP_REDIRECT_URL if native else self._setting("APP_REDIRECT_URL")
        return app_redirect(base_url, self.key, status, **params)


def is_configured(p: OAuthProvider) -> bool:
    return bool(
        p._setting("CLIENT_ID")
        and p._setting("CLIENT_SECRET")
        and p._setting("REDIRECT_URI")
    )


def build_authorize_url(p: OAuthProvider, user_uid: str | None, handoff: str, native: bool = False) -> str | None:
    if not is_configured(p):
        return None
    client_id = p._setting("CLIENT_ID")
    redirect_uri = p._setting("REDIRECT_URI")
    if p.uses_pkce:
        verifier, challenge = p.client.generate_pkce_pair()
        state = create_oauth_state(settings.SESSION_SECRET, handoff, user_uid, verifier=verifier, native=native)
        return p.client.build_authorize_url(client_id, redirect_uri, state, challenge)
    state = create_oauth_state(settings.SESSION_SECRET, handoff, user_uid, native=native)
    return p.client.build_authorize_url(client_id, redirect_uri, state)


def callback_redirect(p: OAuthProvider, code: str | None, state: str | None, error: str | None) -> str:
    """Returns the app URL to redirect the browser to. Nothing is signed in
    yet -- the app passes the code and state back with its handoff."""
    native = is_native_state(state or "", settings.SESSION_SECRET)
    if error or not code or not state:
        logger.warning("%s callback missing code/state or carrying an error: %s", p.label, error)
        return p.redirect("error", native)
    return p.redirect("pending", native, code=code, state=state)


async def complete_signin(p: OAuthProvider, db, data: dict) -> dict:
    """Exchanges the provider code for a session token, or links the account
    when the state carries a user. Needs the handoff from the same browser."""
    failed = error_result("SIGN_IN_FAILED", f"{p.label} sign-in failed or expired. Try again.")
    code, state, handoff = (str(data.get(k) or "") for k in ("code", "state", "handoff"))

    valid, linked_user_uid, code_verifier = verify_oauth_state(state, settings.SESSION_SECRET, handoff)
    if not code or not valid or (p.uses_pkce and not code_verifier):
        logger.warning(
            "%s sign-in state rejected (expired, tampered, other browser, or no PKCE verifier)", p.label
        )
        return failed

    try:
        if p.uses_pkce:
            tokens = await p.client.exchange_code(
                p._setting("CLIENT_ID"),
                p._setting("CLIENT_SECRET"),
                code,
                p._setting("REDIRECT_URI"),
                code_verifier,
            )
        else:
            tokens = await p.client.exchange_code(
                p._setting("CLIENT_ID"), p._setting("CLIENT_SECRET"), code, p._setting("REDIRECT_URI")
            )
        profile = await p.client.fetch_profile(tokens["access_token"])
    except Exception as e:
        logger.warning("%s OAuth exchange failed: %s", p.label, e)
        return failed

    provider_user_id = profile.get(p.profile_id_key)
    if not provider_user_id:
        logger.warning("%s profile had no %s", p.label, p.profile_id_key)
        return failed
    provider_user_id = str(provider_user_id)

    if linked_user_uid:
        user_uid = linked_user_uid
    else:
        user_uid = await _resolve_user(p, db, provider_user_id, profile)

    expires_at = (datetime.now(UTC) + timedelta(seconds=tokens.get("expires_in", 3600))).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ"
    )

    display_name = next((profile.get(k) for k in p.display_name_keys if profile.get(k)), None)

    try:
        await execute(
            db,
            p.queries.UPSERT,
            *p.to_db_params(
                user_uid,
                provider_user_id,
                display_name,
                await encrypt_token(tokens["access_token"]) or "",
                await encrypt_token(tokens.get("refresh_token")) or "",
                expires_at,
                tokens.get("scope"),
            ),
        )
    except Exception as e:
        logger.warning("%s account upsert failed for %s: %s", p.label, user_uid, e)
        return failed
    logger.info("Linked %s account %s for %s", p.label, provider_user_id, user_uid)

    connected = {"status": "success", "message": f"{p.label} connected.", "data": {}}
    if linked_user_uid:
        # Link mode already has a session, so no new token is handed back.
        return connected

    user = await fetch_one(db, user_queries.GET_BY_UID, user_uid)
    if not user:
        logger.warning("%s is linked to a missing account %s", p.label, user_uid)
        return failed
    connected["data"]["token"] = create_session_token(user, settings.SESSION_SECRET)
    return connected


async def _resolve_user(p: OAuthProvider, db, provider_user_id: str, profile: dict) -> str:
    """Find an existing kurl account for this provider identity, or create one.
    Matching by email needs the address verified by both the provider and kurl."""
    linked = await fetch_one(db, p.queries.GET_BY_PROVIDER_ID, provider_user_id)
    if linked:
        return linked["user_uid"]

    email = profile.get("email") if p.has_email else None
    email_verified = profile.get("email_verified") is True
    existing = await fetch_one(db, user_queries.GET_BY_EMAIL, email) if email else None
    if existing:
        if email_verified and existing.get("email_verified_at"):
            return existing["uid"]
        # Address is taken but unproven -- keep the accounts separate.
        email = None

    uid = gen_uid("USR")
    username = await unique_username(db)
    try:
        await execute(db, user_queries.INSERT, *to_user_db_params(uid, email, username, None))
        if email and email_verified:
            await execute(db, user_queries.UPDATE_EMAIL_VERIFIED, uid)
    except Exception as e:
        logger.warning("Failed to create account for %s sign-in: %s", p.label, e)
        raise
    logger.info("Created account %s (%s) via %s sign-in", uid, username, p.label)
    return uid


async def get_linked_account(p: OAuthProvider, db, user_uid: str) -> dict:
    row = await fetch_one(db, p.queries.GET_BY_USER_UID, user_uid)
    return p.public_account(row) if row else {"connected": False}


async def disconnect(p: OAuthProvider, db, user_uid: str) -> None:
    await execute(db, p.queries.DELETE_BY_USER_UID, user_uid)
    logger.info("Unlinked %s account for %s", p.label, user_uid)
