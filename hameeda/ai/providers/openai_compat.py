import logging
import time

from django.conf import settings

from hameeda.core.http import ResilientClient, UpstreamError

from ..toolparse import parse_native, parse_tool_calls, strip_thinking
from ..types import ChatRequest, ChatResult, ProviderError, Usage
from .base import Provider

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)


class OpenAICompatProvider(Provider):
    kind = "openai_compat"

    def __init__(self, spec):
        super().__init__(spec)
        internal = spec.is_local
        headers = dict(spec.headers or {})
        key = self._api_key()
        if key:
            headers["Authorization"] = f"Bearer {key}"
        if not spec.is_local:
            headers.setdefault("HTTP-Referer", getattr(settings, "SITE_URL", ""))
            headers.setdefault("X-Title", "Hameeda")
        self.client = ResilientClient(
            f"llm:{spec.name}", spec.base_url, timeout=(3.05, spec.timeout_s), max_retries=1,
            allow_internal=internal, breaker_threshold=5, breaker_cooldown=20, default_headers=headers,
        )

    def _api_key(self):
        if self.spec.api_key_setting:
            return getattr(settings, self.spec.api_key_setting, "") or ""
        return getattr(settings, "VLLM_API_KEY", "") if self.spec.is_local else ""

    def _payload(self, req: ChatRequest) -> dict:
        body = {
            "model": self.spec.model_id,
            "messages": req.messages,
            "temperature": req.temperature,
            "top_p": req.top_p,
            "max_tokens": min(req.max_tokens, self.spec.max_output),
        }
        if req.stop:
            body["stop"] = req.stop
        if req.seed is not None:
            body["seed"] = req.seed
        if req.tools and self.spec.supports_tools:
            body["tools"] = req.tools
            body["tool_choice"] = req.tool_choice or "auto"
        if req.json_schema and self.spec.supports_json_schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": req.task, "schema": req.json_schema, "strict": True}}
        elif req.json_schema:
            body["response_format"] = {"type": "json_object"}
        extra = dict(self.spec.extra_body or {})
        if self.spec.disable_thinking and self.kind == "vllm":
            extra.setdefault("chat_template_kwargs", {})["enable_thinking"] = False
        if self.kind == "vllm":
            extra.setdefault("repetition_penalty", 1.05)
        body.update(extra)
        return body

    def chat(self, req: ChatRequest) -> ChatResult:
        if not self.spec.is_local and not self._api_key():
            raise ProviderError(f"{self.spec.name}: no API key configured", retryable=False)
        started = time.perf_counter()
        try:
            data = self.client.json("POST", "chat/completions", json=self._payload(req), idempotent=True,
                                    timeout=(3.05, min(req.timeout_s, self.spec.timeout_s)))
        except UpstreamError as exc:
            retryable = exc.retryable or (exc.status in (None, 408, 409, 429) or (exc.status or 0) >= 500)
            raise ProviderError(f"{self.spec.name}: {exc}", retryable=retryable, status=exc.status) from exc
        try:
            choice = data["choices"][0]
            msg = choice.get("message") or {}
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"{self.spec.name}: malformed response") from exc
        content = strip_thinking(msg.get("content") or "")
        calls = parse_native(msg.get("tool_calls"))
        if not calls and req.tools:
            names = {t["function"]["name"] for t in req.tools}
            content, calls = parse_tool_calls(content, names)
        usage = data.get("usage") or {}
        return ChatResult(
            content=content,
            tool_calls=calls,
            usage=Usage(int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)),
            model=self.spec.model_id,
            provider=self.spec.name,
            finish_reason=choice.get("finish_reason") or "",
            latency_ms=round((time.perf_counter() - started) * 1000, 1),
            raw=None,
        )

    def health(self) -> dict:
        try:
            data = self.client.json("GET", "models", retry=False, timeout=(1.5, 3))
            ids = [m.get("id") for m in data.get("data", [])]
            return {"model": self.spec.name, "ok": True, "served": ids[:5]}
        except Exception as exc:
            _log.debug("suppressed %s", "error", exc_info=True)
            return {"model": self.spec.name, "ok": False, "error": str(exc)[:160]}


class VLLMProvider(OpenAICompatProvider):
    kind = "vllm"

    def _payload(self, req):
        body = super()._payload(req)
        if req.json_schema and "response_format" in body and not self.spec.supports_json_schema:
            body.pop("response_format")
            body["guided_json"] = req.json_schema
        return body
