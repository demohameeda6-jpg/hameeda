import logging
import threading
import time
from decimal import Decimal

from django.conf import settings

from hameeda.core.circuit import breaker


def model_breaker(name):
    return breaker(f"model:{name}", failure_threshold=4, cooldown_s=30)
from hameeda.core.observability import current_request_id, metrics, span

from . import config, tokens
from .providers import build
from .types import AllProvidersFailed, ChatRequest, ChatResult, ProviderError

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)


class RoutingContext:
    def __init__(self, org=None, user_id=None, conversation_id=None, privacy=None, allow_cloud=None):
        self.org = org
        self.user_id = user_id
        self.conversation_id = conversation_id
        ai_settings = (getattr(org, "ai_settings", None) or {}) if org is not None else {}
        self.privacy = privacy or ai_settings.get("privacy", getattr(settings, "AI_DEFAULT_PRIVACY", "hybrid"))
        self.allow_cloud = allow_cloud if allow_cloud is not None else self.privacy != "local_only"


class HybridRouter:
    def __init__(self):
        self._providers = {}
        self._lock = threading.Lock()
        self._health_cache = {}

    def provider(self, name):
        with self._lock:
            p = self._providers.get(name)
            if p is None:
                p = build(config.spec(name))
                self._providers[name] = p
            return p

    def reset(self):
        with self._lock:
            self._providers.clear()
        config.reset()

    def _cloud_budget_ok(self, ctx: RoutingContext) -> bool:
        if ctx.org is None:
            return True
        try:
            from hameeda.billing.quotas import cloud_ai_allowed
            return cloud_ai_allowed(ctx.org)
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            return True

    def candidates(self, task: str, req: ChatRequest, ctx: RoutingContext):
        chain = config.routes().get(task) or config.routes().get("reply", [])
        need = tokens.messages_tokens(req.messages) + req.max_tokens
        out, skipped = [], []
        for name in chain:
            spec = config.spec(name)
            if not spec.is_local and not ctx.allow_cloud:
                skipped.append((name, "privacy"))
                continue
            if not spec.is_local and not self._cloud_budget_ok(ctx):
                skipped.append((name, "budget"))
                continue
            if need > spec.context_window:
                skipped.append((name, "context"))
                continue
            if not model_breaker(name).allow():
                skipped.append((name, "circuit_open"))
                continue
            out.append(name)
        return out, skipped

    def chat(self, req: ChatRequest, ctx: RoutingContext = None) -> ChatResult:
        ctx = ctx or RoutingContext()
        task = req.task
        names, skipped = self.candidates(task, req, ctx)
        errors = [(n, r) for n, r in skipped]
        if not names:
            raise AllProvidersFailed(task, errors or [("none", "no route configured")])
        chain_log = []
        for depth, name in enumerate(names):
            spec = config.spec(name)
            prov = self.provider(name)
            mb = model_breaker(name)
            if not prov.acquire(timeout=min(5.0, req.timeout_s / 4)):
                errors.append((name, "saturated"))
                chain_log.append(f"{name}:saturated")
                metrics.llm_fallbacks.labels(task, name, names[depth + 1] if depth + 1 < len(names) else "none", "saturated").inc()
                continue
            started = time.perf_counter()
            try:
                with span("llm.chat", model=name, task=task):
                    result = prov.chat(req)
                if req.tools is None and not (result.content or "").strip():
                    raise ProviderError(f"{name}: empty completion")
                mb.record_success()
            except ProviderError as exc:
                elapsed = time.perf_counter() - started
                metrics.llm_seconds.labels(name, spec.model_id, task, "error").observe(elapsed)
                if exc.retryable:
                    mb.record_failure()
                errors.append((name, str(exc)[:200]))
                chain_log.append(f"{name}:error")
                self._record(ctx, task, spec, None, "error", str(exc)[:255], elapsed, depth)
                nxt = names[depth + 1] if depth + 1 < len(names) else "none"
                metrics.llm_fallbacks.labels(task, name, nxt, "error").inc()
                logger.warning("model %s failed for %s, falling back to %s: %s", name, task, nxt, exc)
                continue
            except Exception as exc:
                elapsed = time.perf_counter() - started
                mb.record_failure()
                errors.append((name, repr(exc)[:200]))
                chain_log.append(f"{name}:crash")
                self._record(ctx, task, spec, None, "crash", repr(exc)[:255], elapsed, depth)
                logger.exception("model %s crashed for %s", name, task)
                continue
            finally:
                prov.release()
            elapsed = time.perf_counter() - started
            metrics.llm_seconds.labels(name, spec.model_id, task, "ok").observe(elapsed)
            metrics.llm_tokens.labels(name, spec.model_id, "prompt").inc(result.usage.prompt_tokens)
            metrics.llm_tokens.labels(name, spec.model_id, "completion").inc(result.usage.completion_tokens)
            chain_log.append(f"{name}:ok")
            result.fallback_chain = chain_log
            self._record(ctx, task, spec, result, "ok", "", elapsed, depth)
            return result
        raise AllProvidersFailed(task, errors)

    def _record(self, ctx, task, spec, result, outcome, error, elapsed, depth):
        if not getattr(settings, "AI_RECORD_INVOCATIONS", True):
            return
        try:
            from .models import ModelInvocation
            pt = result.usage.prompt_tokens if result else 0
            ct = result.usage.completion_tokens if result else 0
            cost = Decimal(str(round(pt / 1000 * spec.cost_in_per_1k + ct / 1000 * spec.cost_out_per_1k, 6)))
            ModelInvocation.objects.create(
                org_id=getattr(ctx.org, "pk", None), user_id=ctx.user_id, conversation_id=ctx.conversation_id,
                task=task, model_name=spec.name, model_id=spec.model_id, locality=spec.locality, outcome=outcome,
                error=error, prompt_tokens=pt, completion_tokens=ct, latency_ms=round(elapsed * 1000, 1),
                cost_usd=cost, fallback_depth=depth, request_id=current_request_id(),
            )
            if result and ctx.org is not None:
                try:
                    from hameeda.billing.quotas import meter_tokens
                    meter_tokens(ctx.org, spec, pt, ct)
                except Exception:
                    logger.debug("metering skipped", exc_info=True)
        except Exception:
            logger.debug("invocation record failed", exc_info=True)

    def health_snapshot(self):
        now = time.time()
        cached = self._health_cache.get("all")
        if cached and now - cached[0] < 15:
            return cached[1]
        out = {}
        for name in config.models():
            try:
                out[name] = self.provider(name).health()
            except Exception as exc:
                _log.debug("suppressed %s", "error", exc_info=True)
                out[name] = {"ok": False, "error": str(exc)[:120]}
            out[name]["circuit"] = model_breaker(name).state()
        self._health_cache["all"] = (now, out)
        return out

    def complete_json(self, task: str, system: str, user: str, schema: dict, ctx: RoutingContext = None,
                      max_tokens: int = 400, temperature: float = 0.0, timeout_s: float = 20.0):
        req = ChatRequest(
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            task=task, temperature=temperature, max_tokens=max_tokens, json_schema=schema, timeout_s=timeout_s,
        )
        result = self.chat(req, ctx)
        return result.json(), result

    def complete_text(self, task: str, system: str, user: str, ctx: RoutingContext = None, max_tokens: int = 400,
                      temperature: float = 0.3, timeout_s: float = 25.0):
        req = ChatRequest(
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            task=task, temperature=temperature, max_tokens=max_tokens, timeout_s=timeout_s,
        )
        result = self.chat(req, ctx)
        return result.content.strip(), result


router = HybridRouter()
