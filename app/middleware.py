from urllib.parse import quote

from django.http import HttpResponseRedirect
from django.urls import get_script_prefix, set_script_prefix
from django.utils import translation
from django.utils.cache import patch_vary_headers

from .i18n_config import (
    COUNTRIES,
    DEFAULT_COUNTRY,
    DEFAULT_LANGUAGE,
    is_valid_country,
    languages_for,
)

COOKIE_COUNTRY = "hameeda_country"
COOKIE_LANG = "hameeda_lang"
COOKIE_AGE = 60 * 60 * 24 * 365

PASSTHROUGH = ("admin/", "static/", "media/", "walkthrough/", "webhooks/", "gmail/callback/", "instagram/callback/", "favicon.ico",
               "hooks/", "api/v1/", "healthz", "readyz", "metrics", "billing/razorpay/")


def set_pref_cookies(response, country, lang):
    kw = dict(max_age=COOKIE_AGE, samesite="Lax")
    response.set_cookie(COOKIE_COUNTRY, country, **kw)
    response.set_cookie(COOKIE_LANG, lang, **kw)


def get_profile(user, fallback_country):
    from .models import UserProfile
    profile, _ = UserProfile.objects.get_or_create(user=user, defaults={"country": fallback_country})
    return profile


class CountryLocaleMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        original_prefix = get_script_prefix()
        try:
            return self._handle(request)
        finally:
            set_script_prefix(original_prefix)

    def _handle(self, request):
        cookie_country = request.COOKIES.get(COOKIE_COUNTRY)
        if not is_valid_country(cookie_country):
            cookie_country = None

        profile = None
        if request.user.is_authenticated:
            profile = get_profile(request.user, cookie_country or DEFAULT_COUNTRY)
        request.profile = profile
        preferred = (profile.country if profile else None) or cookie_country or DEFAULT_COUNTRY
        if not is_valid_country(preferred):
            preferred = DEFAULT_COUNTRY

        full_path = request.path_info
        stripped = full_path.lstrip("/")
        first, _sep, rest = stripped.partition("/")
        prefixed = False

        if first in COUNTRIES:
            country = first
            inner = "/" + rest
            if profile and profile.country != country and request.method in ("GET", "HEAD"):
                return self._redirect(profile.country, inner, request)
            request.path_info = inner
            set_script_prefix(f"/{country}/")
            prefixed = True
        elif stripped.startswith(PASSTHROUGH):
            country = preferred
        else:
            country = preferred
            if request.method in ("GET", "HEAD"):
                return self._redirect(country, full_path, request)
            set_script_prefix(f"/{country}/")
            prefixed = True

        request.country = country

        lang = profile.language if profile else request.COOKIES.get(COOKIE_LANG)
        if lang not in languages_for(country):
            lang = DEFAULT_LANGUAGE
        translation.activate(lang)
        request.LANGUAGE_CODE = lang

        response = self.get_response(request)

        if prefixed:
            response.headers.setdefault("Content-Language", lang)
            patch_vary_headers(response, ("Cookie",))
            if request.COOKIES.get(COOKIE_COUNTRY) != country or request.COOKIES.get(COOKIE_LANG) != lang:
                if not any(c in response.cookies for c in (COOKIE_COUNTRY, COOKIE_LANG)):
                    set_pref_cookies(response, country, lang)
        return response

    @staticmethod
    def _redirect(country, path, request):
        url = f"/{country}{quote(path)}"
        qs = request.META.get("QUERY_STRING")
        if qs:
            url += "?" + qs
        return HttpResponseRedirect(url)
