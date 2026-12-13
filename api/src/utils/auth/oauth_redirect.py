from urllib.parse import urlencode


def app_redirect(base_url: str, provider_key: str, status: str, **params: str) -> str:
    return f"{base_url}?{urlencode({provider_key: status, **params})}"
