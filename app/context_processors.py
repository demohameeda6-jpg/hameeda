import logging

from django.utils.translation import get_language

from .i18n_config import (
    COUNTRIES,
    DEFAULT_COUNTRY,
    LANGUAGE_NAMES,
    RTL_LANGUAGES,
    languages_for,
)

_log = logging.getLogger(__name__)


def locale(request):
    country = getattr(request, "country", DEFAULT_COUNTRY)
    lang = getattr(request, "LANGUAGE_CODE", None) or get_language() or "en"
    profile = getattr(request, "profile", None)

    path = request.path_info
    if request.META.get("QUERY_STRING"):
        path += "?" + request.META["QUERY_STRING"]

    return {
        "country": country,
        "country_name": COUNTRIES[country]["name"],
        "country_prefix": f"/{country}",
        "LANGUAGE_CODE": lang,
        "LANGUAGE_DIR": "rtl" if lang in RTL_LANGUAGES else "ltr",
        "LAYOUT_DIR": "ltr",
        "language_name": LANGUAGE_NAMES.get(lang, lang),
        "country_options": [(slug, c["name"]) for slug, c in COUNTRIES.items()],
        "language_options": [(code, LANGUAGE_NAMES[code]) for code in languages_for(country)],
        "locale_map": {slug: [[code, LANGUAGE_NAMES[code]] for code in c["languages"]] for slug, c in COUNTRIES.items()},
        "show_language_popup": bool(profile and not profile.language_chosen),
        "current_path": path,
    }


def agent_badges(request):
    user = getattr(request, "user", None)
    if not (user and user.is_authenticated):
        return {}
    try:
        from .agent_alerts import stale_listings
        from .views_app import needs_you_count
        return {"needs_you_count": needs_you_count(user), "stale_listing_count": stale_listings(user).count()}
    except Exception:
        _log.debug("suppressed %s", "error", exc_info=True)
        return {}
