"""
Spotify Auth Controller
Sign in with Spotify: identity only, anonymous or linked to an existing session.
"""

from functools import partial

from api.controllers.oauth import oauth_signin
from clients import spotify_oauth_client
from db.queries.streaming_accounts import account_queries
from models.streaming_account import public_account, to_db_params

PROVIDER = oauth_signin.OAuthProvider(
    key="spotify",
    label="Spotify",
    settings_prefix="SPOTIFY",
    client=spotify_oauth_client,
    queries=account_queries("spotify_accounts", "spotify_user_id"),
    to_db_params=to_db_params,
    public_account=partial(public_account, id_column="spotify_user_id", id_key="spotifyUserId"),
    profile_id_key="id",
    display_name_keys=("display_name",),
)


def is_configured() -> bool:
    return oauth_signin.is_configured(PROVIDER)


def build_authorize_url(user_uid: str | None, handoff: str, native: bool = False) -> str | None:
    return oauth_signin.build_authorize_url(PROVIDER, user_uid, handoff, native)


def callback_redirect(code: str | None, state: str | None, error: str | None) -> str:
    return oauth_signin.callback_redirect(PROVIDER, code, state, error)


async def complete_signin(db, data: dict) -> dict:
    return await oauth_signin.complete_signin(PROVIDER, db, data)


async def get_linked_account(db, user_uid: str) -> dict:
    return await oauth_signin.get_linked_account(PROVIDER, db, user_uid)


async def disconnect(db, user_uid: str) -> None:
    await oauth_signin.disconnect(PROVIDER, db, user_uid)
