import contextvars
import json
import logging
import re
import time
import uuid
from contextlib import contextmanager

_request_id = contextvars.ContextVar("request_id", default="")
_org_id = contextvars.ContextVar("org_id", default=None)
_trace = contextvars.ContextVar("trace", default=None)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s-]{8,14}\d)(?!\d)")
TOKEN_RE = re.compile(r"(?i)(access_token|token|secret|password|authorization|api[_-]?key)([\"'=:\s]+)([A-Za-z0-9._\-/+=]{8,})")
AADHAAR_RE = re.compile(r"(?<!\d)\d{4}\s?\d{4}\s?\d{4}(?!\d)")
PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")


def scrub(text: str) -> str:
    if not text:
        return text
    text = TOKEN_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}***", text)
    text = EMAIL_RE.sub(lambda m: m.group(0)[0] + "***@" + m.group(0).split("@")[-1], text)
    text = AADHAAR_RE.sub("[aadhaar]", text)
    text = PAN_RE.sub("[pan]", text)
    text = PHONE_RE.sub(lambda m: "***" + re.sub(r"\D", "", m.group(0))[-3:], text)
    return text


def current_request_id() -> str:
    return _request_id.get()


def set_request_id(value: str | None = None) -> str:
    rid = value or uuid.uuid4().hex
    _request_id.set(rid)
    return rid


def set_org(org_id):
    _org_id.set(org_id)


def current_org_id():
    return _org_id.get()


class ContextFilter(logging.Filter):
    def filter(self, record):
        record.request_id = _request_id.get() or "-"
        record.org_id = _org_id.get() or "-"
        return True


class ScrubFilter(logging.Filter):
    def filter(self, record):
        try:
            msg = record.getMessage()
        except (TypeError, ValueError):
            return True
        cleaned = scrub(msg)
        if cleaned != msg:
            record.msg = cleaned
            record.args = ()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record):
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
            "org_id": getattr(record, "org_id", "-"),
        }
        for key in ("event", "duration_ms", "model", "channel", "conversation_id", "task"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


_installed = False


def install_log_filters():
    global _installed
    if _installed:
        return
    root = logging.getLogger()
    for h in root.handlers:
        h.addFilter(ContextFilter())
        h.addFilter(ScrubFilter())
    _installed = True


class _Noop:
    def labels(self, *a, **k):
        return self

    def inc(self, *a, **k):
        pass

    def observe(self, *a, **k):
        pass

    def set(self, *a, **k):
        pass

    def dec(self, *a, **k):
        pass


class _Metrics:
    def __init__(self):
        try:
            from prometheus_client import Counter, Gauge, Histogram
        except ImportError:
            self._noop()
            return
        lat = (0.05, 0.1, 0.25, 0.5, 1, 2, 4, 8, 15, 30, 60)
        self.http_client_seconds = Histogram("hameeda_http_client_seconds", "Outbound HTTP latency", ["client", "outcome"], buckets=lat)
        self.llm_seconds = Histogram("hameeda_llm_seconds", "LLM call latency", ["provider", "model", "task", "outcome"], buckets=lat)
        self.llm_tokens = Counter("hameeda_llm_tokens_total", "LLM tokens", ["provider", "model", "kind"])
        self.llm_fallbacks = Counter("hameeda_llm_fallbacks_total", "Router fallbacks", ["task", "from_provider", "to_provider", "reason"])
        self.pipeline_seconds = Histogram("hameeda_pipeline_stage_seconds", "Reply pipeline stage latency", ["stage", "channel"], buckets=lat)
        self.pipeline_outcomes = Counter("hameeda_pipeline_outcomes_total", "Reply pipeline outcomes", ["channel", "outcome"])
        self.webhooks = Counter("hameeda_webhooks_total", "Webhook events received", ["channel", "kind", "outcome"])
        self.outbox = Counter("hameeda_outbox_total", "Outbound messages", ["channel", "status"])
        self.outbox_lag = Histogram("hameeda_outbox_lag_seconds", "Time from enqueue to send", ["channel"], buckets=lat)
        self.guardrail_hits = Counter("hameeda_guardrail_hits_total", "Guardrail interventions", ["guard", "action"])
        self.inference_seconds = Histogram("hameeda_inference_seconds", "Local inference service latency", ["op"], buckets=lat)
        self.queue_depth = Gauge("hameeda_queue_depth", "Celery queue depth", ["queue"])
        self.tasks = Counter("hameeda_tasks_total", "Background tasks", ["task", "outcome"])

    def _noop(self):
        n = _Noop()
        for name in ("http_client_seconds", "llm_seconds", "llm_tokens", "llm_fallbacks", "pipeline_seconds",
                     "pipeline_outcomes", "webhooks", "outbox", "outbox_lag", "guardrail_hits", "inference_seconds",
                     "queue_depth", "tasks"):
            setattr(self, name, n)


metrics = _Metrics()


class Span:
    def __init__(self, name, parent=None, **attrs):
        self.name = name
        self.parent = parent
        self.attrs = attrs
        self.children = []
        self.started = time.perf_counter()
        self.duration_ms = None
        self.error = None

    def end(self, error=None):
        self.duration_ms = round((time.perf_counter() - self.started) * 1000, 2)
        self.error = repr(error) if error else None

    def to_dict(self):
        return {"name": self.name, "ms": self.duration_ms, "attrs": self.attrs, "error": self.error,
                "children": [c.to_dict() for c in self.children]}


@contextmanager
def span(name, **attrs):
    parent = _trace.get()
    s = Span(name, parent, **attrs)
    if parent is not None:
        parent.children.append(s)
    token = _trace.set(s)
    otel = None
    try:
        from opentelemetry import trace as ot
        otel = ot.get_tracer("hameeda").start_as_current_span(name, attributes={k: str(v) for k, v in attrs.items()})
        otel.__enter__()
    except Exception:
        logging.getLogger("hameeda.otel").debug("tracing error suppressed", exc_info=True)
        otel = None
    try:
        yield s
    except Exception as exc:
        s.end(exc)
        raise
    else:
        s.end()
    finally:
        _trace.reset(token)
        if otel is not None:
            try:
                otel.__exit__(None, None, None)
            except Exception:
                logging.getLogger("hameeda.otel").debug("tracing error suppressed", exc_info=True)
                pass


@contextmanager
def timed(histogram, *labels):
    started = time.perf_counter()
    try:
        yield
    finally:
        histogram.labels(*labels).observe(time.perf_counter() - started)
