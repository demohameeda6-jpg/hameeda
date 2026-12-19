import ipaddress
import logging
import random
import socket
import time
from urllib.parse import urlparse

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter

from .circuit import breaker
from .observability import current_request_id, metrics

logger = logging.getLogger(__name__)

RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}
DEFAULT_TIMEOUT = (3.05, 20)
MAX_RESPONSE_BYTES = 20 * 1024 * 1024


class EgressDenied(Exception):
    pass


class UpstreamError(Exception):
    def __init__(self, message, status=None, body=None, retryable=False):
        super().__init__(message)
        self.status = status
        self.body = body
        self.retryable = retryable


def _is_private(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return True
    return False


def check_egress(url: str, allow_internal: bool = False):
    parsed = urlparse(url)
    if parsed.scheme not in ("https", "http"):
        raise EgressDenied(f"scheme {parsed.scheme} not allowed")
    host = (parsed.hostname or "").lower()
    if not host:
        raise EgressDenied("missing host")
    internal = set(getattr(settings, "INTERNAL_SERVICE_HOSTS", ()))
    if host in internal:
        if not allow_internal:
            raise EgressDenied(f"internal host {host} not allowed here")
        return
    allow = getattr(settings, "EGRESS_ALLOWLIST", None)
    if allow and not any(host == a or host.endswith("." + a) for a in allow):
        raise EgressDenied(f"host {host} not in egress allowlist")
    if parsed.scheme != "https" and not settings.DEBUG:
        raise EgressDenied("plain http egress is blocked")
    if _is_private(host) and not settings.DEBUG:
        raise EgressDenied(f"host {host} resolves to a private address")


class ResilientClient:
    def __init__(self, name: str, base_url: str = "", timeout=DEFAULT_TIMEOUT, max_retries: int = 3,
                 backoff_base: float = 0.4, backoff_cap: float = 8.0, allow_internal: bool = False,
                 breaker_threshold: int = 8, breaker_cooldown: int = 30, default_headers=None):
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.backoff_cap = backoff_cap
        self.allow_internal = allow_internal
        self.breaker = breaker(f"http:{name}", failure_threshold=breaker_threshold, cooldown_s=breaker_cooldown)
        self.session = requests.Session()
        adapter = HTTPAdapter(pool_connections=20, pool_maxsize=50, max_retries=0)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)
        self.default_headers = dict(default_headers or {})

    def _url(self, path: str) -> str:
        if path.startswith("http://") or path.startswith("https://"):
            return path
        return f"{self.base_url}/{path.lstrip('/')}"

    def _sleep(self, attempt: int, retry_after=None):
        if retry_after:
            try:
                delay = min(float(retry_after), self.backoff_cap)
                time.sleep(delay)
                return
            except ValueError:
                pass
        delay = min(self.backoff_cap, self.backoff_base * (2 ** attempt))
        time.sleep(random.uniform(0, delay))

    def request(self, method: str, path: str, *, retry: bool = True, idempotent=None, **kw):
        url = self._url(path)
        check_egress(url, self.allow_internal)
        kw.setdefault("timeout", self.timeout)
        headers = {**self.default_headers, **(kw.pop("headers", None) or {})}
        rid = current_request_id()
        if rid:
            headers.setdefault("X-Request-ID", rid)
        kw["headers"] = headers
        kw.setdefault("allow_redirects", False)
        if idempotent is None:
            idempotent = method.upper() in ("GET", "HEAD", "PUT", "DELETE", "OPTIONS")
        attempts = (self.max_retries + 1) if retry else 1
        last_exc = None
        for attempt in range(attempts):
            if not self.breaker.allow():
                raise UpstreamError(f"{self.name} circuit open", retryable=True)
            started = time.perf_counter()
            try:
                resp = self.session.request(method, url, stream=True, **kw)
                content = resp.raw.read(MAX_RESPONSE_BYTES + 1, decode_content=True)
                if len(content) > MAX_RESPONSE_BYTES:
                    raise UpstreamError(f"{self.name} response too large", status=resp.status_code)
                resp._content = content
                resp._content_consumed = True
            except (requests.ConnectionError, requests.Timeout) as exc:
                metrics.http_client_seconds.labels(self.name, "error").observe(time.perf_counter() - started)
                self.breaker.record_failure()
                last_exc = UpstreamError(f"{self.name} network error: {exc}", retryable=True)
                if attempt + 1 < attempts and (idempotent or isinstance(exc, requests.ConnectTimeout)):
                    self._sleep(attempt)
                    continue
                raise last_exc from exc
            elapsed = time.perf_counter() - started
            metrics.http_client_seconds.labels(self.name, str(resp.status_code // 100) + "xx").observe(elapsed)
            if resp.status_code in RETRY_STATUS:
                if resp.status_code >= 500:
                    self.breaker.record_failure()
                last_exc = UpstreamError(f"{self.name} HTTP {resp.status_code}", status=resp.status_code,
                                         body=resp.text[:2000], retryable=True)
                if attempt + 1 < attempts and (idempotent or resp.status_code == 429):
                    self._sleep(attempt, resp.headers.get("Retry-After"))
                    continue
                raise last_exc
            self.breaker.record_success()
            if resp.status_code >= 400:
                raise UpstreamError(f"{self.name} HTTP {resp.status_code}", status=resp.status_code,
                                    body=resp.text[:2000], retryable=False)
            return resp
        raise last_exc or UpstreamError(f"{self.name} failed")

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, **kw):
        return self.request("POST", path, **kw)

    def delete(self, path, **kw):
        return self.request("DELETE", path, **kw)

    def json(self, method, path, **kw):
        resp = self.request(method, path, **kw)
        try:
            return resp.json()
        except ValueError:
            return {}
