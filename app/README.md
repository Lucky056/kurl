# kurl app

Flutter app (iOS, Android, Web).

## Setup

```bash
flutter pub get
flutter run
```

## Web

```bash
flutter run -d chrome --web-port 5173
```

## Config

API base URL is set in `lib/app/config.dart`. Release builds hit `https://kurl-api.fromlost.com`. Debug builds probe `localhost:8787` (pywrangler dev) and fall back to prod if the worker is offline. `/api/kurl` needs no API key. If the API has `APP_CLIENT_TOKEN` set, native builds need `--dart-define=KURL_CLIENT_TOKEN=<token>`. The API key is reserved for the `/admin` console and other protected endpoints.
