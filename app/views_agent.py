import logging
import re
import time
from collections import Counter
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.mail import send_mail
from django.db.models import Avg, Count
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as tr
from django.views.decorators.http import require_POST

from .models import (
    AgentProfile,
    AgentReview,
    Property,
    WhatsAppChannel,
    ensure_agent_profile,
)
from .uploads import UploadError, check_image
from .views import _phone_digits, _price_display, _split_list

_log = logging.getLogger(__name__)

MAX_CARDS = 200


get_or_create_profile = ensure_agent_profile


def _contact_digits(profile):
    raw = profile.phone
    if not raw:
        ch = (WhatsAppChannel.objects.filter(user_id=profile.user_id, active=True)
              .exclude(display_phone_number="").order_by("-connected_at").first())
        raw = ch.display_phone_number if ch else ""
    return _phone_digits(raw, "india")


def _plural(n, one, many):
    return f"{n} {one if n == 1 else many}"


def _card(p):
    kind = p.get_property_type_display()
    parts = []
    if p.bedrooms:
        parts.append(f"{p.bedrooms} bed")
    parts.append(kind)
    first_line = (p.address or "").split(",")[0].strip()
    return {
        "uuid": p.uuid,
        "title": p.title,
        "image": p.cover_url(),
        "place": first_line[:40] if first_line else p.city,
        "spec": " · ".join(parts),
        "price": _price_display(p),
        "deal": p.listing_type,
        "deal_label": "For rent" if p.listing_type == "rent" else "For sale",
        "ptype": p.property_type,
        "ptype_label": kind,
        "area": p.area_sqft,
    }


def agent_short(request, slug):
    profile = get_object_or_404(AgentProfile, slug=slug, is_public=True)
    return redirect(profile.get_absolute_url())


def agent_profile(request, state, city, slug):
    profile = get_object_or_404(AgentProfile.objects.select_related("user"), slug=slug)
    owner_view = request.user.is_authenticated and request.user.pk == profile.user_id
    if not profile.is_public and not owner_view:
        raise Http404

    if (state, city) != (profile.state_slug, profile.city_slug):
        return redirect(profile.get_absolute_url(), permanent=True)

    name = profile.display_name or profile.user.get_full_name() or profile.user.username
    props = list(Property.objects.filter(owner=profile.user, status="available")
                 .prefetch_related("images")
                 .order_by("-is_featured", "-created_at")[:MAX_CARDS])
    cards = [_card(p) for p in props]

    sale = [c for c in cards if c["deal"] == "sale"]
    rent = [c for c in cards if c["deal"] == "rent"]
    types = Counter(c["ptype_label"] for c in cards)
    type_filters = [{"key": k, "label": k, "count": n} for k, n in types.most_common()]

    reviews = list(profile.reviews.filter(is_approved=True))
    agg = profile.reviews.filter(is_approved=True).aggregate(avg=Avg("rating"), n=Count("id"))
    avg = round(agg["avg"], 1) if agg["avg"] else None

    areas = _split_list(profile.areas)
    languages = _split_list(profile.languages)
    where = profile.city or (areas[0] if areas else "")

    summary = ""
    if cards:
        bits = [_plural(n, k.lower(), k.lower() + "s") for k, n in types.most_common()]
        prices = [float(p.price) for p in props if p.price]
        summary = f"{name} currently has {len(cards)} {'property' if len(cards) == 1 else 'properties'} available"
        if where:
            summary += f" in {where}"
        summary += ": " + ", ".join(bits) + "."
        if prices:
            lo = next(c for c, p in zip(cards, props) if float(p.price) == min(prices))["price"]
            hi = next(c for c, p in zip(cards, props) if float(p.price) == max(prices))["price"]
            if lo != hi:
                summary += f" Prices run from {lo} to {hi}."
        if areas:
            summary += " Areas covered: " + ", ".join(areas) + "."

    digits = _contact_digits(profile)
    page_url = request.build_absolute_uri()
    wa_hi = quote(f"Hi {name}, I found your page on Hameeda ({page_url})")
    wa_sell = quote(f"Hi {name}, I want to sell my property. Can we talk? ({page_url})")

    faq = []
    if sale:
        faq.append((f"What properties does {name} have for sale?",
                    f"{name} has {_plural(len(sale), 'property', 'properties')} for sale right now. See the list above for prices and photos."))
    if rent:
        faq.append((f"What properties does {name} have for rent?",
                    f"{name} has {_plural(len(rent), 'property', 'properties')} for rent right now."))
    if areas:
        faq.append((f"Which areas does {name} cover?", ", ".join(areas) + "."))
    if profile.experience_years:
        faq.append((f"How long has {name} been working in property?",
                    f"{name} has {_plural(profile.experience_years, 'year', 'years')} of experience."))
    if languages:
        faq.append((f"What languages does {name} speak?", ", ".join(languages) + "."))
    faq.append((f"How do I contact {name}?",
                "Use the WhatsApp or Call buttons on this page." if digits
                else "Open any property and use the “Request a call back” form."))

    place_line = " · ".join(x for x in [profile.agency] + areas[:4] if x)
    context = {
        "profile": profile,
        "name": name,
        "initial": (name[:1] or "A").upper(),
        "place_line": place_line,
        "cards": cards,
        "n_cards": len(cards),
        "n_sale": len(sale),
        "n_rent": len(rent),
        "type_filters": type_filters,
        "summary": summary,
        "where": where,
        "reviews": reviews,
        "review_count": agg["n"],
        "avg": avg,
        "avg_stars": int(round(avg)) if avg else 0,
        "areas": areas,
        "languages": languages,
        "digits": digits,
        "wa_link": f"https://wa.me/{digits}?text={wa_hi}" if digits else "",
        "wa_sell": f"https://wa.me/{digits}?text={wa_sell}" if digits else "",
        "tel_link": f"tel:+{digits}" if digits else "",
        "faq": faq,
        "owner_view": owner_view,
        "og_image": request.build_absolute_uri(profile.photo_src or (cards[0]["image"] if cards else "") or "/static/logo.png"),
        "page_url": page_url,
        "max_cards": 12,
    }
    return render(request, "agent/profile.html", context)


@require_POST
def agent_review(request, slug):
    profile = get_object_or_404(AgentProfile.objects.select_related("user"), slug=slug, is_public=True)

    if request.POST.get("website"):
        return JsonResponse({"ok": True, "pending": True})

    stamps = [t for t in request.session.get("rev_times", []) if t > time.time() - 3600]
    if len(stamps) >= 3:
        return JsonResponse({"ok": False, "error": tr("Too many requests. Please try again later.")}, status=429)

    name = (request.POST.get("name") or "").strip()[:120]
    text = (request.POST.get("text") or "").strip()[:600]
    try:
        rating = int(request.POST.get("rating") or 5)
    except ValueError:
        rating = 0
    if not name:
        return JsonResponse({"ok": False, "field": "name", "error": tr("Please enter your name.")}, status=400)
    if not 1 <= rating <= 5:
        return JsonResponse({"ok": False, "field": "rating", "error": tr("Choose a rating from 1 to 5.")}, status=400)
    if len(text) < 5:
        return JsonResponse({"ok": False, "field": "text", "error": tr("Please write a line about your experience.")}, status=400)

    AgentReview.objects.create(agent=profile, name=name, rating=rating, text=text, is_approved=False)
    request.session["rev_times"] = stamps + [time.time()]

    if profile.user.email:
        try:
            send_mail(
                subject="New review waiting for your approval",
                message=f"{name} left a {rating}-star review on your Hameeda page:\n\n{text}\n\n"
                        f"Approve or delete it from your dashboard: My public profile.",
                from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
                recipient_list=[profile.user.email],
                fail_silently=True,
            )
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            pass
    return JsonResponse({"ok": True, "pending": True})


@login_required
def agent_profile_edit(request):
    profile = get_or_create_profile(request.user)

    if request.method == "POST":
        p = request.POST
        profile.display_name = (p.get("display_name") or "").strip()[:100]
        profile.agency = (p.get("agency") or "").strip()[:120]
        profile.photo_url = (p.get("photo_url") or "").strip()[:500]
        profile.bio = (p.get("bio") or "").strip()[:2000]
        profile.city = (p.get("city") or "").strip()[:100]
        profile.state = (p.get("state") or "").strip()[:100]
        profile.areas = (p.get("areas") or "").strip()[:300]
        profile.languages = (p.get("languages") or "").strip()[:200]
        profile.phone = (p.get("phone") or "").strip()[:40]
        profile.is_public = p.get("is_public") == "on"
        yrs = re.sub(r"\D", "", p.get("experience_years") or "")
        profile.experience_years = min(int(yrs), 80) if yrs else None
        if profile.photo_url and not profile.photo_url.lower().startswith(("http://", "https://")):
            profile.photo_url = ""
            messages.error(request, tr("Photo link must start with http:// or https://"))

        upload = request.FILES.get("photo")
        if upload:
            try:
                check_image(upload)
            except UploadError as exc:
                messages.error(request, str(exc))
            else:
                if profile.photo:
                    profile.photo.delete(save=False)
                profile.photo = upload
        elif p.get("remove_photo") == "1":
            if profile.photo:
                profile.photo.delete(save=False)
            profile.photo = ""
            profile.photo_url = ""
        profile.save()
        messages.success(request, tr("Profile saved."))
        return redirect("agent_profile_edit")

    context = {
        "profile": profile,
        "pending": profile.reviews.filter(is_approved=False),
        "approved": profile.reviews.filter(is_approved=True),
        "n_props": Property.objects.filter(owner=request.user, status="available").count(),
        "public_url": request.build_absolute_uri(profile.get_absolute_url()),
        "max_image_mb": getattr(settings, "MAX_IMAGE_MB", 5),
    }
    return render(request, "agent/edit.html", context)


@login_required
@require_POST
def agent_review_moderate(request, review_id):
    review = get_object_or_404(AgentReview, pk=review_id, agent__user=request.user)
    action = request.POST.get("action")
    if action == "approve":
        review.is_approved = True
        review.save(update_fields=["is_approved"])
        messages.success(request, tr("Review is now live on your page."))
    elif action == "delete":
        review.delete()
        messages.success(request, tr("Review deleted."))
    return redirect("agent_profile_edit")
