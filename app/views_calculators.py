from functools import cache, lru_cache
from pathlib import Path

from django.http import Http404
from django.shortcuts import render

from . import calculators as calc

_ASSETS = Path(__file__).resolve().parent / "static" / "calculators"


@cache
def _asset(name):
    return (_ASSETS / name).read_text(encoding="utf-8")


def _country(request):
    return getattr(request, "country", None) or "in"


def _ctx(request, **extra):
    country = _country(request)
    ctx = {
        "categories": calc.categories(),
        "currency": calc.currency_for(country),
        "currencies": calc.CURRENCIES,
        "css": _asset("calculators.css"),
    }
    ctx.update(extra)
    return ctx


def calculators_index(request):
    groups = [{"cat": c, "items": calc.in_category(c["slug"])} for c in calc.categories()]
    return render(request, "calculators/index.html", _ctx(request, groups=groups, total=len(calc.all_calculators())))


def calculators_category(request, cat):
    category = calc.get_category(cat)
    if not category:
        raise Http404("No such calculator section")
    return render(request, "calculators/category.html", _ctx(request, category=category, items=calc.in_category(cat)))


def calculators_detail(request, cat, slug):
    item = calc.get_calculator(cat, slug)
    if not item:
        raise Http404("No such calculator")
    category = calc.get_category(cat)
    related = [c for c in calc.in_category(cat) if c["slug"] != slug][:8]
    js = "\n".join(_asset(f) for f in ("engine.js", f"cat-{cat}.js", "page.js"))
    return render(request, "calculators/detail.html", _ctx(request, item=item, category=category, related=related, js=js))
