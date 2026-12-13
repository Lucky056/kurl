# kurl api

Cloudflare Workers Python service. Source under `src/`. Deployed via `pywrangler`.

## Setup

```bash
pip install uv
uv tool install workers-py
```

## Run locally

```bash
pywrangler dev
```

Serves on `http://localhost:8787`. Live reload on file change.

## Deploy

```bash
pywrangler deploy
```

## .env

Copy `.env.example` to `.env` and fill in what is needed.

Production secrets are set via `pywrangler secret put <NAME>`.

## Self-hosting

A resolver-only instance needs a Cloudflare account, a KV namespace and keys for the platforms to support.

1. Create the cache: `pywrangler kv namespace create CACHE`
2. In `wrangler.toml`, replace the `kv_namespaces` id and remove the `d1_databases` and `send_email` blocks
3. Deploy: `pywrangler deploy`
4. Set `KURL_API_KEY` and the platform keys: `pywrangler secret put <NAME>`

Then call `POST /api/kurl` on the deployed URL, see [API.md](../.assets/API.md).

For accounts and analytics, keep the `d1_databases` block, run `pywrangler d1 create kurl`, replace `database_id` and apply the schemas:

```bash
for f in src/db/schemas/*.sql; do pywrangler d1 execute kurl --remote --file="$f"; done
```

Accounts also need the domains in `src/app/constants/network.py` and the `*_APP_REDIRECT_URL` secrets changed.

## Client guard

Setting `APP_CLIENT_TOKEN` limits `/api/kurl` to web origins in `ALLOWED_ORIGINS` (`src/app/constants/network.py`), requests with a matching `X-Client-Token`, and requests with the `X-API-Key`. Delete the secret to open it again.

Native app builds pass the token with `--dart-define=KURL_CLIENT_TOKEN=<token>`. It can be extracted from a build, so it deters misuse but does not prevent it.

## Admin

`https://kurl-api.fromlost.com/admin/` — login with `KURL_API_KEY`. Shows match quality per platform, approx misses, totals, recent events.
