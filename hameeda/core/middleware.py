import logging
import secrets
import time

from django.conf import settings
from django.http import JsonResponse

from . import ratelimit
from .observability import set_org, set_request_id

logger = logging.getLogger("hameeda.access")

AUTH_LIMITS = (
    ("/login/send-otp/", "otp_send", 5, 900),
    ("/signup/send-otp/", "otp_send", 5, 900),
    ("/login/verify-otp/", "otp_verify", 10, 900),
    ("/signup/verify-otp/", "otp_verify", 10, 900),
    ("/login/password/", "login_pw", 10, 600),
    ("/api/", "api", 600, 60),
)


class RequestIdMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        incoming = request.META.get("HTTP_X_REQUEST_ID", "")
        rid = incoming if incoming and len(incoming) <= 64 and incoming.replace("-", "").isalnum() else None
        request.request_id = set_request_id(rid)
        started = time.perf_counter()
        response = self.get_response(request)
        response["X-Request-ID"] = request.request_id
        ms = round((time.perf_counter() - started) * 1000, 1)
        if not request.path.startswith(("/static/", "/healthz", "/metrics")):
            logger.info("%s %s %s %sms", request.method, request.path, response.status_code, ms,
                        extra={"event": "http_access", "duration_ms": ms})
        set_org(None)
        return response


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.csp_nonce = secrets.token_urlsafe(16)
        response = self.get_response(request)
        csp = getattr(settings, "CONTENT_SECURITY_POLICY", "")
        if csp and "Content-Security-Policy" not in response:
            header = "Content-Security-Policy-Report-Only" if getattr(settings, "CSP_REPORT_ONLY", False) else "Content-Security-Policy"
            response[header] = csp.replace("{nonce}", request.csp_nonce)
        response.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.setdefault("X-Content-Type-Options", "nosniff")
        response.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(self)")
        response.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        if request.path.startswith(("/api/", "/hooks/")):
            response.setdefault("Cache-Control", "no-store")
        return response


class AuthRateLimitMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method in ("POST", "PUT", "PATCH", "DELETE") or request.path.startswith("/api/"):
            for prefix, scope, limit, window in AUTH_LIMITS:
                if request.path.startswith(prefix):
                    ident = ratelimit.client_ip(request)
                    d = ratelimit.hit(f"{scope}:{ident}", limit, window)
                    if not d.allowed:
                        resp = JsonResponse({"error": "rate_limited", "retry_after_ms": d.retry_after_ms}, status=429)
                        resp["Retry-After"] = str(max(1, d.retry_after_ms // 1000))
                        return resp
                    break
        return self.get_response(request)


class TenantMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.org = None
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            from .tenancy import activate, org_for_user
            try:
                request.org = org_for_user(user)
                activate(request.org)
                if request.org is not None and not request.org.is_active and not request.path.startswith(("/logout", "/billing", "/static")):
                    return JsonResponse({"error": "organization_suspended"}, status=403)
            except Exception:
                logger.exception("tenant resolution failed")
        return self.get_response(request)
