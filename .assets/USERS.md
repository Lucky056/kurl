# Accounts

Optional account system: email/password or sign in with Spotify/SoundCloud/YouTube, preferred platform, kurl history. Kurling itself stays fully anonymous by default. An account adds history, friends to message, and a preferred platform that kurls sent to you are re-resolved into.

Deezer sign-in was removed (Deezer closed new app registration, so it could never go live). Recoverable from git history if that changes.

## Auth

Session: JWT, `Authorization: Bearer <token>`, signed with `SESSION_SECRET`, 30 days. Each carries the account's `session_version`, checked on every request. A password change, a password reset or `logout-all` raises it, which revokes every earlier session. Plain logout is client-side discard. Separate from the shared `X-API-Key` admin check in `middleware/auth.py`.

Password hashing: `hashlib.pbkdf2_hmac("sha256", ...)`, 120,000 iterations.

## Endpoints

| Endpoint | Auth | Notes |
|---|---|---|
| `POST /api/auth/signup` | Public | `{email, password}` -> `{token, user}`. Username auto-generated (`utils/kurlname`, a coolname adjective plus a music noun). |
| `POST /api/auth/login` | Public | `{email, password}` -> `{token, user}` |
| `POST /api/auth/forgot-password` | Public | Always returns success, regardless of whether the email exists |
| `POST /api/auth/reset-password` | Token | `{token, password}` |
| `POST /api/auth/verify-email` | Public | `{token}` |
| `POST /api/auth/resend-verification` | Session | |
| `GET /api/auth/profile` | Session | |
| `POST /api/auth/logout-all` | Session | Revokes every session, including this one |
| `PATCH /api/auth/profile` | Session | `{email?, username?, preferredPlatform?, notifyEmail?, password?}`. Changing `password` also returns a new `token`. `email` only settable once (accounts with no email, e.g. SoundCloud sign-in) |
| `GET/DELETE /api/auth/spotify` | Session | Status / disconnect |
| `GET /api/auth/spotify/start` | Optional | Session present -> link mode, absent -> sign-in. `?client=native` returns to the mobile app at `kurl://settings` |
| `GET /api/auth/spotify/callback` | Public | Provider's own redirect, forwards `code` and `state` to the app |
| `POST /api/auth/spotify/callback` | State token and handoff | `{code, state, handoff}` -> `{token}`, or `{}` in link mode |
| `GET/DELETE /api/auth/soundcloud` | Session | Same shape as Spotify |
| `GET /api/auth/soundcloud/start` | Optional | |
| `GET /api/auth/soundcloud/callback` | Public | |
| `POST /api/auth/soundcloud/callback` | State token and handoff | |
| `GET/DELETE /api/auth/google` | Session | Same shape as Spotify. Button labelled "YouTube" |
| `GET /api/auth/google/start` | Optional | |
| `GET /api/auth/google/callback` | Public | |
| `POST /api/auth/google/callback` | State token and handoff | |
| `GET /api/kurls` | Session | Last 100, newest first |
| `DELETE /api/kurls/:uid` | Session | |
| `GET /api/friends` | Session | Accepted friends, incoming and outgoing pending |
| `POST /api/friends` | Session | `{username}` -> pending request |
| `POST /api/friends/:uid/accept` | Session | Addressee only |
| `DELETE /api/friends/:uid` | Session | Decline, cancel, or unfriend |
| `GET /api/messages` | Session | Thread list with unread counts |
| `GET /api/messages/:uid` | Session | Thread history, marks read |
| `POST /api/messages` | Session | `{toUsername\|toUid\|threadUid, body?, kurl?}` |
| `POST /api/messages/:uid/read` | Session | Mark read |
| `DELETE /api/messages/:uid` | Session | Delete own message |

## Sign in with a platform

One flow, two modes, shared across all three providers: an existing session on `/start` means link mode (tie the platform to that account), no session means anonymous sign-in (find or create an account for that identity). Mode is baked into the `state` param, not a second code path.

State/CSRF token: `utils/oauth_state.py`, stateless signed JWT, 10 min expiry, signed with `SESSION_SECRET`. Optional `user_uid` claim = link mode. Optional `verifier` claim carries a PKCE code verifier for providers that need one back at token exchange (SoundCloud).

`/start` also returns a random `handoff`, which the app keeps in browser storage. The state carries only its hash. The callback sends `code` and `state` to the app, and the app posts them back with the handoff to get a session token, so only the browser or app that started a sign-in can finish it.

| | Spotify | SoundCloud | Google (YouTube) |
|---|---|---|---|
| Grant | authorization_code | authorization_code + PKCE | authorization_code |
| Token exchange | POST, HTTP Basic auth, JSON response | POST, `client_id`/`secret` in body, JSON response | POST, `client_id`/`secret` in body, JSON response |
| `state` param | Standard, echoed back | Standard, echoed back | Standard, echoed back |
| Refresh token | Yes | Yes | Only on first consent (or forced re-consent) |
| Email available | Yes | **No**: match by provider user id only | Yes |

SoundCloud and Google's OAuth clients don't reuse `clients/platforms/_oauth.py`'s shared token-exchange helper (built for Spotify's Basic-auth dialect). Each is a standalone client matching its own provider's contract.

Google's identity client (`clients/google_oauth_client.py`, `GOOGLE_CLIENT_ID`/`SECRET`) is entirely separate from `settings.YOUTUBE_API_KEY`, an unrelated Data API v3 key used for catalog search.

`access_token`/`refresh_token` are encrypted before being written (`utils/token_crypto.py`, AES-256-GCM via `crypto.subtle`, key in `TOKEN_ENCRYPTION_KEY`). Encryption fails closed: no key configured, or the FFI call fails, and the row gets an empty string instead of plaintext. Untested outside a real deploy -- `crypto.subtle` doesn't exist under pytest's plain CPython.

## Friends and messages

Friends are a request/accept graph. A pair has one row either direction (`friends` unique index), status `pending` then `accepted`. Sending a message or starting a thread needs an accepted friendship.

Threads are one row per user pair, stored sorted (`user_a_uid` < `user_b_uid`) so the pair is canonical. `last_message_at` orders the thread list; `last_read_a_at` / `last_read_b_at` are each side's read pointer, and unread is the count of messages newer than that pointer.

A message carries text (`body`), an attached kurl, or both -- a CHECK enforces one is present. `kurl` is a JSON snapshot of the sender's resolved result; `kurl_recipient` is the same track re-resolved into the recipient's preferred platform (`{target_url, platform, via}`), filled best-effort at send time and left null when the platforms match or the resolve misses.

On send, when the recipient has `notify_email = 1` and an email address, a best-effort "new message" email goes out (`emails/social.py`). The send never fails on a resolve or email error.

## Schema

| Table | Key columns |
|---|---|
| `users` | `uid`, `email` (nullable), `username`, `password_hash` (nullable), `preferred_platform`, `email_verified_at`, `notify_email`, `session_version` |
| `friends` | `uid`, `requester_uid`, `addressee_uid`, `status` (pending/accepted), `responded_at` |
| `threads` | `uid`, `user_a_uid`, `user_b_uid` (sorted pair, unique), `last_message_at`, `last_read_a_at`, `last_read_b_at` |
| `messages` | `uid`, `thread_uid`, `sender_uid`, `body` (nullable), `kurl` (nullable JSON), `kurl_recipient` (nullable JSON) |
| `kurls` | `uid`, `user_uid`, `source_url`, `target_url`, `platform`, `via`, `title`, `artist` |
| `spotify_accounts` | `user_uid` (unique), `spotify_user_id`, `display_name`, `access_token`, `refresh_token`, `expires_at`, `scope` |
| `soundcloud_accounts` | `user_uid` (unique), `soundcloud_user_id`, `display_name`, `access_token`, `refresh_token`, `expires_at`, `scope` |
| `google_accounts` | `user_uid` (unique), `google_user_id`, `display_name`, `access_token`, `refresh_token` (nullable), `expires_at`, `scope` |

No migration runner. Schema files are applied to D1 by hand (`wrangler d1 execute --file=...`). Apply `friends`, `threads` then `messages` in that order (`messages` has a foreign key to `threads`). `notify_email` is added to existing databases with `ALTER TABLE users ADD COLUMN notify_email INTEGER NOT NULL DEFAULT 1`, and `session_version` with `ALTER TABLE users ADD COLUMN session_version INTEGER NOT NULL DEFAULT 0`.

## Known gaps

- No token refresh implemented for any provider (tokens stored, unused after linking, identity only, no library/playlist scopes).
- No rate limiting specific to signup/login beyond the generic per-IP limiter.
