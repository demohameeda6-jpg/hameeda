import logging

import requests

from .integrations import graph_url

logger = logging.getLogger(__name__)


def send_instagram_message(page_access_token, recipient_id, text):
    try:
        response = requests.post(
            graph_url("me/messages"),
            headers={"Authorization": f"Bearer {page_access_token}"},
            json={"recipient": {"id": recipient_id}, "message": {"text": text}},
            timeout=15,
        )
    except requests.RequestException as exc:
        logger.error("Instagram request error: %s", exc)
        return False

    if response.status_code != 200:
        logger.error("Instagram send failed: %s %s", response.status_code, response.text[:500])
        return False
    return True


def fetch_instagram_profile(ig_user_id, access_token):
    for fields in ("name,username", "username"):
        try:
            r = requests.get(
                graph_url(ig_user_id),
                params={"fields": fields},
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=5,
            )
            data = r.json()
        except (requests.RequestException, ValueError):
            return {}
        if isinstance(data, dict) and (data.get("username") or data.get("name")):
            return {k: str(data[k]).strip() for k in ("name", "username") if data.get(k)}
    return {}


def fetch_instagram_username(ig_user_id, access_token):
    return fetch_instagram_profile(ig_user_id, access_token).get("username")
