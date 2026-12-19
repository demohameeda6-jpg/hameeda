from django.conf import settings

from hameeda.core.http import ResilientClient, UpstreamError

_client = None


def graph_version():
    return getattr(settings, "WHATSAPP_GRAPH_VERSION", "") or settings.META_GRAPH_VERSION


def client():
    global _client
    if _client is None:
        _client = ResilientClient("whatsapp", f"https://graph.facebook.com/{graph_version()}", timeout=(3.05, 20),
                                  max_retries=2, breaker_threshold=10, breaker_cooldown=30)
    return _client


def token_for(account):
    return getattr(settings, "WHATSAPP_ACCESS_TOKEN", "") or account.access_token


def call(method, path, account=None, token=None, **kw):
    tok = token or (token_for(account) if account is not None else "")
    headers = {"Authorization": f"Bearer {tok}"} if tok else {}
    return client().request(method, path, headers=headers, **kw)


__all__ = ["UpstreamError", "call", "client", "token_for"]
