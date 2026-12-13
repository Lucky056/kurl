"""
OAuth Auth Routes (shared)
HTTP endpoints common to every streaming-platform sign-in.
"""

import secrets
from urllib.parse import parse_qs, urlparse

from api.middleware.session_auth import get_session_user_uid, require_session
from utils.http.response import json_error, json_response, parse_json_body, redirect, respond

_ERROR_STATUS = {"SIGN_IN_FAILED": 400}


async def status(controller, db, request):
    user_uid, error = await require_session(db, request)
    if error:
        return error
    account = await controller.get_linked_account(db, user_uid)
    return json_response({"status": "success", "data": account})


async def start(controller, label, code, db, request):
    # No session required -- full sign-in when absent, link mode when present.
    user_uid = await get_session_user_uid(db, request)
    native = parse_qs(urlparse(str(request.url)).query).get("client") == ["native"]
    # Kept by the app and never put in a URL -- only this browser or device can finish.
    handoff = secrets.token_urlsafe(32)
    url = controller.build_authorize_url(user_uid, handoff, native)
    if not url:
        return json_error(f"{label} sign-in is not configured.", 503, code=code)
    return json_response({"status": "success", "data": {"url": url, "handoff": handoff}})


async def callback(controller, db, request):
    qs = parse_qs(urlparse(str(request.url)).query)
    redirect_url = controller.callback_redirect(
        qs.get("code", [None])[0], qs.get("state", [None])[0], qs.get("error", [None])[0]
    )
    return redirect(redirect_url)


async def complete(controller, db, request):
    body = await parse_json_body(request)
    return respond(await controller.complete_signin(db, body), _ERROR_STATUS)


async def disconnect(controller, label, db, request):
    user_uid, error = await require_session(db, request)
    if error:
        return error
    await controller.disconnect(db, user_uid)
    return json_response({"status": "success", "message": f"{label} disconnected."})
