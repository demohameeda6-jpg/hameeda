import json
import logging
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from hameeda.core.http import ResilientClient, UpstreamError

from ..base import ChannelAdapter, SendResult, classify_graph_error

logger = logging.getLogger(__name__)

STANDARD_WINDOW = timedelta(hours=24)
HUMAN_AGENT_WINDOW = timedelta(days=7)
_client = None


def client():
    global _client
    if _client is None:
        _client = ResilientClient("instagram", f"https://graph.facebook.com/{settings.META_GRAPH_VERSION}",
                                  timeout=(3.05, 15), max_retries=2, breaker_threshold=10, breaker_cooldown=30)
    return _client


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


class InstagramAdapter(ChannelAdapter):
    name = "instagram"
    rate_per_sec = 2.0
    burst = 6
    max_text = 1000

    def account_for(self, outbound):
        from app.models import InstagramChannel
        return InstagramChannel.objects.filter(ig_user_id=outbound.account_ref, active=True).first()

    def can_send_freeform(self, conversation, human=False) -> bool:
        last = (conversation.ig_messages.exclude(sender__in=("agent", "owner")).exclude(body="")
                .order_by("-timestamp").values_list("timestamp", flat=True).first())
        window = HUMAN_AGENT_WINDOW if human else STANDARD_WINDOW
        return bool(last and timezone.now() - last < window - timedelta(minutes=2))

    def _post(self, account, body):
        try:
            resp = client().request("POST", "me/messages", headers=_auth(account.access_token), json=body, idempotent=False)
            data = resp.json()
        except UpstreamError as exc:
            try:
                payload = json.loads(exc.body or "{}")
            except ValueError:
                payload = {}
            return classify_graph_error(exc.status or 0, payload)
        return SendResult(True, external_id=data.get("message_id", ""))

    def send(self, outbound) -> SendResult:
        account = self.account_for(outbound)
        if account is None:
            return SendResult(False, error="Instagram account disconnected", retryable=False, permanent=True)
        p = outbound.payload or {}
        body = {"recipient": {"id": outbound.recipient}, "messaging_type": "RESPONSE"}
        if p.get("human_agent") and outbound.origin == "manual":
            body["messaging_type"] = "MESSAGE_TAG"
            body["tag"] = "HUMAN_AGENT"
        if outbound.kind == "interactive" and p.get("template"):
            body["message"] = p["template"]
        elif outbound.kind == "interactive" and p.get("quick_replies"):
            body["message"] = {"text": p.get("text", "")[: self.max_text], "quick_replies": [
                {"content_type": "text", "title": q["title"][:20], "payload": q["id"][:1000]} for q in p["quick_replies"][:13]]}
        elif outbound.kind == "media":
            body["message"] = {"attachment": {"type": p.get("media_type", "image"), "payload": {"url": p["link"]}}}
        else:
            body["message"] = {"text": (p.get("text") or "")[: self.max_text]}
        return self._post(account, body)

    def private_reply(self, account, comment_id, text):
        body = {"recipient": {"comment_id": comment_id}, "message": {"text": text[: self.max_text]}}
        try:
            resp = client().request("POST", f"{account.ig_user_id}/messages", headers=_auth(account.access_token), json=body,
                                    idempotent=False)
            return SendResult(True, external_id=resp.json().get("message_id", ""))
        except UpstreamError as exc:
            try:
                payload = json.loads(exc.body or "{}")
            except ValueError:
                payload = {}
            return classify_graph_error(exc.status or 0, payload)

    def public_reply(self, account, comment_id, text):
        try:
            resp = client().request("POST", f"{comment_id}/replies", headers=_auth(account.access_token),
                                    data={"message": text[:300]}, idempotent=False)
            return SendResult(True, external_id=resp.json().get("id", ""))
        except UpstreamError as exc:
            return SendResult(False, error=str(exc)[:200], retryable=False)

    def media_info(self, account, media_id):
        key = f"igmedia:{media_id}"
        hit = cache.get(key)
        if hit is not None:
            return hit
        try:
            data = client().request("GET", media_id, headers=_auth(account.access_token),
                                    params={"fields": "caption,permalink,media_type,timestamp"}, timeout=(2, 6)).json()
        except UpstreamError:
            data = {}
        out = {k: data.get(k, "") for k in ("caption", "permalink", "media_type")}
        cache.set(key, out, 3600)
        return out

    def set_ice_breakers(self, account, questions, locale="default"):
        body = {"platform": "instagram", "ice_breakers": [{"locale": locale, "call_to_actions": [
            {"question": q["question"][:80], "payload": q["payload"][:1000]} for q in questions[:4]]}]}
        resp = client().request("POST", "me/messenger_profile", headers=_auth(account.access_token), json=body, idempotent=True)
        return resp.json()

    def sender_action(self, account, recipient, action):
        try:
            client().request("POST", "me/messages", headers=_auth(account.access_token),
                             json={"recipient": {"id": recipient}, "sender_action": action}, retry=False, timeout=(2, 5))
        except UpstreamError:
            pass

    def before_reply(self, conversation, inbound_row):
        account = conversation.instagram_channel
        if account:
            self.sender_action(account, conversation.sender, "mark_seen")
            self.sender_action(account, conversation.sender, "typing_on")

    def profile(self, account, user_id):
        key = f"igp:{account.pk}:{user_id}"
        hit = cache.get(key)
        if hit is not None:
            return hit
        out = {}
        for fields in ("name,username,profile_pic,follower_count,is_user_follow_business", "username"):
            try:
                data = client().request("GET", user_id, headers=_auth(account.access_token), params={"fields": fields},
                                        timeout=(2, 5)).json()
            except UpstreamError:
                continue
            if data.get("username") or data.get("name"):
                out = {k: data[k] for k in ("name", "username", "follower_count", "is_user_follow_business") if k in data}
                break
        cache.set(key, out, 86400 if out else 3600)
        return out


adapter = InstagramAdapter()
