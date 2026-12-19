from rest_framework import authentication, exceptions, permissions, throttling

from hameeda.core import apikeys, ratelimit
from hameeda.core.tenancy import activate, can, org_for_user


class ApiKeyPrincipal:
    is_authenticated = True
    is_anonymous = False

    def __init__(self, key):
        self.key = key
        self.org = key.org
        self.pk = None
        self.id = None

    def __str__(self):
        return f"apikey:{self.key.prefix}"


class ApiKeyAuthentication(authentication.BaseAuthentication):
    keyword = "Bearer"

    def authenticate(self, request):
        header = authentication.get_authorization_header(request).decode("latin-1")
        if not header.startswith(f"{self.keyword} hmd_"):
            return None
        raw = header[len(self.keyword) + 1:].strip()
        key = apikeys.authenticate(raw, ratelimit.client_ip(request))
        if key is None:
            raise exceptions.AuthenticationFailed("invalid or revoked API key")
        activate(key.org)
        request.org = key.org
        return ApiKeyPrincipal(key), key

    def authenticate_header(self, request):
        return self.keyword


class SessionOrgAuthentication(authentication.SessionAuthentication):
    def authenticate(self, request):
        res = super().authenticate(request)
        if res is None:
            return None
        user, _ = res
        request.org = org_for_user(user)
        activate(request.org)
        return res


def owner_user(request):
    if isinstance(request.user, ApiKeyPrincipal):
        return request.user.org.owner
    return request.user


class ScopedPermission(permissions.BasePermission):
    def has_permission(self, request, view):
        scope = getattr(view, "required_scopes", {}).get(request.method) or getattr(view, "required_scope", None)
        perm = getattr(view, "required_permissions", {}).get(request.method) or getattr(view, "required_permission", None)
        if isinstance(request.user, ApiKeyPrincipal):
            return scope is None or request.user.key.has_scope(scope)
        if not request.user or not request.user.is_authenticated:
            return False
        org = getattr(request, "org", None) or org_for_user(request.user)
        return perm is None or can(request.user, org, perm)


class OrgRateThrottle(throttling.BaseThrottle):
    limit = 600
    window = 60

    def allow_request(self, request, view):
        org = getattr(request, "org", None)
        ident = f"org{org.pk}" if org is not None else ratelimit.client_ip(request)
        d = ratelimit.hit(f"api:{ident}", self.limit, self.window)
        self._wait = d.retry_after_ms / 1000
        return d.allowed

    def wait(self):
        return getattr(self, "_wait", 1)
