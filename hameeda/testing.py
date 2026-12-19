from contextlib import contextmanager
from unittest import mock

from hameeda.ai.toolparse import parse_tool_calls, strip_thinking
from hameeda.ai.types import AllProvidersFailed, ChatResult, Usage

REPLY_TASKS = ("reply", "reply_repair")


class FakeLLM:
    def __init__(self, replies=None, fn=None, json_replies=None):
        self.seq = list(replies) if isinstance(replies, list) else None
        self.single = replies if not isinstance(replies, list) else None
        self.fn = fn
        self.json_replies = dict(json_replies or {})
        self.calls = []
        self.requests = []

    def _next(self, req):
        if self.fn is not None:
            return self.fn(req.messages)
        if self.seq is not None:
            return self.seq.pop(0) if self.seq else ""
        return self.single or ""

    def chat(self, req, ctx=None):
        self.requests.append(req)
        if req.task not in REPLY_TASKS:
            if req.task in self.json_replies:
                return ChatResult(content=self.json_replies[req.task], provider="fake", model="fake")
            raise AllProvidersFailed(req.task, [("fake", "not scripted")])
        self.calls.append(list(req.messages))
        content = strip_thinking(self._next(req) or "")
        calls = []
        if req.tools:
            content, calls = parse_tool_calls(content, {t["function"]["name"] for t in req.tools})
        return ChatResult(content=content, tool_calls=calls, usage=Usage(10, 10), provider="fake", model="fake")


@contextmanager
def fake_llm(replies=None, fn=None, json_replies=None):
    from hameeda.ai.router import router
    if callable(replies) and fn is None:
        fn, replies = replies, None
    llm = FakeLLM(replies, fn, json_replies)
    with mock.patch.object(router, "chat", llm.chat):
        yield llm


@contextmanager
def fake_sends(result_id="ext.1", ok=True):
    from hameeda.channels.base import SendResult
    res = SendResult(ok, external_id=result_id if ok else "", error="" if ok else "rejected", retryable=False, permanent=not ok)
    with mock.patch("hameeda.channels.whatsapp.adapter.WhatsAppAdapter.send", return_value=res) as wa, \
         mock.patch("hameeda.channels.instagram.adapter.InstagramAdapter.send", return_value=res) as ig, \
         mock.patch("hameeda.channels.email.adapter.EmailAdapter.send", return_value=res) as em, \
         mock.patch("hameeda.channels.whatsapp.adapter.WhatsAppAdapter.before_reply"), \
         mock.patch("hameeda.channels.instagram.adapter.InstagramAdapter.before_reply"):
        yield {"whatsapp": wa, "instagram": ig, "email": em}


class NetworkBlocked(OSError):
    pass


NETWORK_ATTEMPTS = []


def _block_network():
    import socket
    real_getaddrinfo = socket.getaddrinfo
    local = {"localhost", "127.0.0.1", "::1", ""}

    def guarded(host, *args, **kwargs):
        if host not in local:
            NETWORK_ATTEMPTS.append(str(host))
            raise NetworkBlocked(f"tests may not reach the network (tried {host})")
        return real_getaddrinfo(host, *args, **kwargs)
    socket.getaddrinfo = guarded
    return real_getaddrinfo


def _restore_network(real):
    import socket
    socket.getaddrinfo = real


try:
    from django.test.runner import DiscoverRunner

    class NoNetworkRunner(DiscoverRunner):
        def setup_test_environment(self, **kwargs):
            super().setup_test_environment(**kwargs)
            self._real_getaddrinfo = _block_network()

        def teardown_test_environment(self, **kwargs):
            _restore_network(self._real_getaddrinfo)
            super().teardown_test_environment(**kwargs)

        def suite_result(self, suite, result, **kwargs):
            failures = super().suite_result(suite, result, **kwargs)
            if NETWORK_ATTEMPTS:
                import sys
                sys.stderr.write(f"\nFAILED: tests tried to reach the network: {sorted(set(NETWORK_ATTEMPTS))}\n")
                failures += 1
            return failures
except ImportError:
    pass
