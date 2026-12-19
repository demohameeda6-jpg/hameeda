import hashlib
import hmac
import json
import logging
import os
import urllib.parse

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

GOOGLE_AUTH_URI = "https://accounts.google.com/o/oauth2/auth"
GOOGLE_TOKEN_URI = "https://oauth2.googleapis.com/token"


def google_client_config() -> dict:
    if settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET:
        return {
            "web": {
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "auth_uri": GOOGLE_AUTH_URI,
                "token_uri": GOOGLE_TOKEN_URI,
                "redirect_uris": [settings.GOOGLE_REDIRECT_URI],
            }
        }
    path = settings.GOOGLE_CLIENT_SECRET_FILE
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            cfg = json.load(fh)
        logger.warning("Using %s for Google OAuth; prefer GOOGLE_CLIENT_ID/SECRET in .env", path)
        return cfg
    raise RuntimeError("Google OAuth is not configured: set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env")


def google_client_id_secret() -> tuple:
    cfg = google_client_config()
    web = cfg.get("web") or cfg.get("installed") or {}
    return web["client_id"], web["client_secret"]


def google_flow(state=None, scopes=None):
    from google_auth_oauthlib.flow import Flow

    os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"
    if settings.GOOGLE_REDIRECT_URI.startswith("http://"):
        os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"

    return Flow.from_client_config(
        google_client_config(),
        scopes=scopes or settings.GOOGLE_SCOPES,
        state=state,
        redirect_uri=settings.GOOGLE_REDIRECT_URI,
    )


def graph_url(path: str = "") -> str:
    return f"https://graph.facebook.com/{settings.META_GRAPH_VERSION}/{path.lstrip('/')}"


def meta_oauth_url(state: str) -> str:
    params = {
        "client_id": settings.META_APP_ID,
        "redirect_uri": settings.META_REDIRECT_URI,
        "scope": ",".join(settings.META_SCOPES),
        "response_type": "code",
        "state": state,
    }
    return (
        f"https://www.facebook.com/{settings.META_GRAPH_VERSION}/dialog/oauth?"
        + urllib.parse.urlencode(params)
    )


def verify_meta_signature(raw_body: bytes, header: str) -> bool:
    if not settings.META_VERIFY_SIGNATURE:
        return True
    if not settings.META_APP_SECRET or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(settings.META_APP_SECRET.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.split("=", 1)[1])


def graph_get(path: str, **params) -> dict:
    r = requests.get(graph_url(path), params=params, timeout=20)
    try:
        return r.json()
    except ValueError:
        return {"error": {"message": f"HTTP {r.status_code}: {r.text[:200]}"}}
