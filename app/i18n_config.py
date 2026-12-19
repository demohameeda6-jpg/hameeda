from django.utils.translation import gettext_lazy as _

DEFAULT_COUNTRY = "in"
DEFAULT_LANGUAGE = "en"

COUNTRIES = {
    "in": {
        "name": _("India"),
        "languages": ["en", "hi", "pa"],
    },
    "dxb": {
        "name": _("Dubai"),
        "languages": ["en", "ar"],
    },
}

LANGUAGE_NAMES = {
    "en": "English",
    "hi": "हिन्दी",
    "pa": "ਪੰਜਾਬੀ",
    "ar": "العربية",
}

RTL_LANGUAGES = {"ar"}

COUNTRY_CHOICES = [(slug, c["name"]) for slug, c in COUNTRIES.items()]


def is_valid_country(slug):
    return slug in COUNTRIES


def languages_for(country):
    return COUNTRIES.get(country, COUNTRIES[DEFAULT_COUNTRY])["languages"]


def is_valid_language(country, lang):
    return lang in languages_for(country)
