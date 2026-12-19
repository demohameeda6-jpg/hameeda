import re
import time
from urllib.parse import quote

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db.models import F
from django.http import JsonResponse
from django.shortcuts import render
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.timezone import now
from django.utils.translation import gettext as tr
from django.views.decorators.http import require_POST

from .models import AgentSettings, Conversation, EmailChannel, FollowUp


def index(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    return render(request, "auth/index.html")


from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.shortcuts import redirect


def login_view(request):
    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")

        user = authenticate(username=username, password=password)
        if user:
            login(request, user)
            return redirect("dashboard")
        else:
            messages.error(request, "Invalid username or password")

    return render(request, "auth/login.html")


def logout_view(request):
    logout(request)
    return redirect("login_with_password")



from django.db.models import Max, Q

from .classify_AI import analyze_lead_status
from .models import InstagramChannel


@login_required
def dashboard(request):
    email_channels = EmailChannel.objects.filter(user=request.user)
    ig_channels = InstagramChannel.objects.filter(user=request.user, active=True)

    conversations = (
        Conversation.objects
        .filter(
            Q(platform="email", email_channel__in=email_channels) |
            Q(platform="instagram", instagram_channel__in=ig_channels)
        )
        .annotate(
            last_msg_email=Max("messages__timestamp"),
            last_msg_ig=Max("ig_messages__timestamp")
        )
    )

    for c in conversations:
        c.last_msg = max(
            filter(None, [c.last_msg_email, c.last_msg_ig]),
            default=None
        )

    conversations = sorted(conversations, key=lambda x: x.last_msg or now(), reverse=True)

    total_leads = len(conversations)
    hot_count = warm_count = cold_count = 0
    total_response_time = response_count = 0

    recent_leads = []

    for conv in conversations[:10]:
        if conv.platform == "email":
            msgs = conv.messages.order_by("timestamp")
        elif conv.platform == "instagram":
            msgs = conv.ig_messages.order_by("timestamp")
        else:
            msgs = []

        history = [
            {
                "role": "assistant" if m.sender == "agent" else "user",
                "content": m.body
            }
            for m in msgs
        ]

        status = analyze_lead_status(history, request.user) if history else "Cold"

        if status == "Hot":
            hot_count += 1
        elif status == "Warm":
            warm_count += 1
        else:
            cold_count += 1

        if conv.platform == "email":
            first_customer = conv.messages.filter(sender="customer").order_by("timestamp").first()
            first_agent = conv.messages.filter(sender="agent").order_by("timestamp").first()
            if first_customer and first_agent:
                total_response_time += (
                    first_agent.timestamp - first_customer.timestamp
                ).total_seconds()
                response_count += 1

        display_name = conv.display_name

        recent_leads.append({
            "id": conv.id,
            "name": display_name,
            "platform": conv.platform,
            "status": status,
            "date": conv.last_msg,
        })

    avg_response_time = (total_response_time / response_count / 60) if response_count else 0
    conversion_rate = (hot_count / total_leads * 100) if total_leads else 0

    hot_ratio = (hot_count / total_leads * 100) if total_leads else 0
    warm_ratio = (warm_count / total_leads * 100) if total_leads else 0
    cold_ratio = (cold_count / total_leads * 100) if total_leads else 0

    hot_leads_list = [
        {
            "name": lead["name"],
            "platform": lead["platform"],
            "date": lead["date"],
        }
        for lead in recent_leads
        if lead["status"] == "Hot"
    ]

    connected_channels = []

    for ch in email_channels:
        connected_channels.append({
            "id": ch.id,
            "name": ch.email,
            "type": "email",
            "icon": "gmail",
            "active": ch.active
        })

    for ig in ig_channels:
        connected_channels.append({
            "id": ig.id,
            "name": ig.username or ig.ig_user_id,
            "type": "instagram",
            "icon": "instagram",
            "active": ig.active
        })

    scheduled_followups = (
        FollowUp.objects
        .filter(
            conversation__in=conversations,
            sent=False,
            scheduled_for__gte=now()
        )
        .select_related(
            "conversation",
            "conversation__email_channel",
            "conversation__instagram_channel"
        )
        .order_by("scheduled_for")[:10]
    )

    followups_data = []

    for fu in scheduled_followups:
        conv = fu.conversation

        if fu.platform == "email" and conv.email_channel:
            followups_data.append({
                "icon": "fa-envelope",
                "scheduled_for": fu.scheduled_for,
                "message": fu.message[:80],
                "lead_name": conv.sender,
            })

        elif fu.platform == "instagram" and conv.instagram_channel:
            followups_data.append({
                "icon": "fa-instagram",
                "scheduled_for": fu.scheduled_for,
                "message": fu.message[:80],
                "lead_name": conv.display_name,
            })

    context = {
        "connected_channels": connected_channels,
        "recent_leads": recent_leads,
        "scheduled_followups": followups_data,
        "conversation_ratios": {
            "hot": round(hot_ratio, 1),
            "warm": round(warm_ratio, 1),
            "cold": round(cold_ratio, 1),
        },
        "hot_leads_list": hot_leads_list,
        "summary": {
            "total_leads": total_leads,
            "hot_leads": hot_count,
            "warm_leads": warm_count,
            "cold_leads": cold_count,
            "conversion_rate": round(conversion_rate, 1),
            "avg_response_time": round(avg_response_time, 1),
        }
    }

    return render(request, "dashboard/dashboard.html", context)


@login_required
def ai_customization(request):
    return redirect("ai_settings")



def _already_connected(request, model, label):
    if model.objects.filter(user=request.user).exists():
        messages.info(request, tr("%(c)s is already connected. Delete it first to connect a different account.") % {"c": label})
        return True
    return False


@login_required
def connect_email(request):
    if _already_connected(request, EmailChannel, "Email"):
        return redirect("connections")
    return render(request, "dashboard/connect_email.html")

from django.utils import timezone


@login_required
def save_email_channel(request):
    if request.method != "POST":
        return redirect("connect_email")
    email = (request.POST.get("email") or "").strip().lower()
    app_password = (request.POST.get("app_password") or "").replace(" ", "")
    if not email or not app_password:
        messages.error(request, "Email and app password are required.")
        return redirect("connect_email")
    if _already_connected(request, EmailChannel, "Email"):
        return redirect("connections")
    EmailChannel.objects.update_or_create(
        user=request.user, email=email, provider="smtp",
        defaults=dict(app_password=app_password, imap_host="imap.gmail.com", smtp_host="smtp.gmail.com",
                      imap_port=993, smtp_port=465, connected_at=timezone.now(), active=True),
    )
    return redirect("dashboard")


@login_required
def inbox(request):
    return redirect("conversations")


@login_required
def conversation_view(request, conv_id):
    from django.shortcuts import get_object_or_404 as _get_or_404
    conv = _get_or_404(Conversation, id=conv_id, platform="email", email_channel__user=request.user)

    msgs = conv.messages.order_by("timestamp")
    return render(request, "dashboard/conversation.html", {"conv": conv, "messages": msgs})


from django.contrib.auth.models import User


def signup_view(request):
    if request.method == "POST":
        username = request.POST.get("username")
        email = request.POST.get("email")
        password = request.POST.get("password")

        if User.objects.filter(username=username).exists():
            messages.error(request, "Username already exists")
            return redirect("signup")

        user = User.objects.create_user(
            username=username,
            email=email,
            password=password
        )
        AgentSettings.objects.create(user=user)

        login(request, user)
        return redirect("dashboard")

    return render(request, "auth/signup.html")


@login_required
def ai_settings_view(request):
    settings_obj, created = AgentSettings.objects.get_or_create(
        user=request.user,
        defaults={
            "agent_name": "Your Property Assistant",
            "tone": "friendly",
            "signature": "Warm regards,\nYour Property Assistant"
        }
    )

    if request.method == "POST":
        p = request.POST
        tone = p.get("tone", settings_obj.tone)
        length = p.get("response_length", settings_obj.response_length)
        settings_obj.agent_name = (p.get("agent_name") or settings_obj.agent_name).strip()[:50]
        settings_obj.tone = tone if tone in ("professional", "friendly", "casual", "empathetic", "enthusiastic", "luxury", "persuasive", "direct") else settings_obj.tone
        settings_obj.signature = p.get("signature", settings_obj.signature).replace("\r\n", "\n").strip()[:500]
        settings_obj.personality = p.get("personality", "").replace("\r\n", "\n").strip()[:1000]
        settings_obj.response_length = length if length in ("concise", "balanced", "detailed") else "concise"
        settings_obj.custom_instructions = p.get("custom_instructions", "").replace("\r\n", "\n").strip()[:2000]
        for flag in ("auto_greeting", "smart_followups", "emoji_support"):
            setattr(settings_obj, flag, flag in p)
        if "office_name" in p:
            settings_obj.office_name = p.get("office_name", "").strip()[:100]
            settings_obj.alert_email = p.get("alert_email", "").strip()[:254]
            settings_obj.alert_whatsapp = re.sub(r"[^\d+ ()-]", "", p.get("alert_whatsapp", "")).strip()[:40]
            settings_obj.daily_summary = "daily_summary" in p
            settings_obj.weekly_listing_check = "weekly_listing_check" in p
        settings_obj.save()
        messages.success(request, tr("Settings saved successfully!"))
        return redirect("ai_settings")

    from .handover import office_person
    from .utils_ai import assistant_name
    return render(request, "dashboard/ai_settings.html", {
        "settings": settings_obj,
        "intro_name": assistant_name(settings_obj),
        "office_default": office_person(AgentSettings(office_name=""), request.user),
    })


def signup_step1(request):
    return render(request, "auth/signup_step1.html")

import secrets
from datetime import timedelta as _td
from datetime import timezone as dt_timezone

from .i18n_config import COUNTRIES, DEFAULT_LANGUAGE, is_valid_country, languages_for
from .middleware import set_pref_cookies
from .models import EmailOTP, UserProfile

OTP_TTL = _td(minutes=10)
OTP_RESEND_AFTER = _td(seconds=30)
OTP_MAX_ATTEMPTS = 5


def _otp_digest(email, otp):
    import hashlib
    import hmac as _hmac

    from django.conf import settings as _s
    return _hmac.new(_s.SECRET_KEY.encode(), f"otp:{email.lower()}:{otp}".encode(), hashlib.sha256).hexdigest()


def _issue_otp(email, subject):
    existing = EmailOTP.objects.filter(email=email).first()
    if existing and timezone.now() - existing.created_at < OTP_RESEND_AFTER:
        return tr("Please wait a few seconds before requesting another code.")
    otp = "".join(secrets.choice("0123456789") for _ in range(6))
    EmailOTP.objects.filter(email=email).delete()
    EmailOTP.objects.create(email=email, otp=_otp_digest(email, otp))
    try:
        send_mail(subject, f"Your OTP is {otp}. It is valid for 10 minutes.", None, [email], fail_silently=False)
    except Exception:
        logger.exception("Could not send OTP mail to %s", email)
        EmailOTP.objects.filter(email=email).delete()
        return tr("Failed to send OTP")
    return None


def _check_otp(email, otp):
    record = EmailOTP.objects.filter(email=email).first()
    if not record:
        return False, tr("OTP not found")
    if timezone.now() - record.created_at > OTP_TTL:
        record.delete()
        return False, tr("OTP expired")
    if record.attempts >= OTP_MAX_ATTEMPTS:
        record.delete()
        return False, tr("Too many attempts. Request a new code.")
    if not otp or not secrets.compare_digest(record.otp, _otp_digest(email, str(otp).strip())):
        record.attempts += 1
        record.save(update_fields=["attempts"])
        return False, tr("Invalid OTP")
    record.delete()
    return True, tr("OTP verified")


def send_signup_otp(request):
    if request.method != "POST":
        return JsonResponse({"success": False, "message": "Invalid request method"})
    email = (request.POST.get("email") or "").strip().lower()
    if not email:
        return JsonResponse({"success": False, "message": tr("Email is required")})
    if User.objects.filter(email__iexact=email).exists():
        return JsonResponse({"success": False, "message": tr("Email is already registered")})
    err = _issue_otp(email, "Your Hameeda Signup OTP")
    if err:
        return JsonResponse({"success": False, "message": err})
    return JsonResponse({"success": True, "message": tr("OTP sent successfully")})


def verify_signup_otp(request):
    if request.method != "POST":
        return JsonResponse({"success": False, "message": "Invalid request"})
    email = (request.POST.get("email") or "").strip().lower()
    ok, message = _check_otp(email, request.POST.get("otp"))
    if ok:
        request.session["signup_verified_email"] = email
    return JsonResponse({"success": ok, "message": message})


def complete_signup(request):
    if request.method != "POST":
        return JsonResponse({"success": False, "message": "Invalid request"})

    email = (request.POST.get("email") or "").strip().lower()
    if not email or request.session.get("signup_verified_email") != email:
        return JsonResponse({"success": False, "message": tr("Email not verified")}, status=403)

    password = request.POST.get("password") or ""
    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError as _VE
    try:
        validate_password(password, User(username=email.split("@")[0], email=email, first_name=request.POST.get("first_name", "")))
    except _VE as exc:
        return JsonResponse({"success": False, "message": " ".join(exc.messages)})
    if User.objects.filter(email__iexact=email).exists():
        return JsonResponse({"success": False, "message": tr("Email already registered")})

    country = (request.POST.get("country") or request.POST.get("region") or "").strip().lower()
    if country not in COUNTRIES:
        return JsonResponse({"success": False, "message": tr("Please select your country")})

    username = email.split("@")[0]
    if User.objects.filter(username=username).exists():
        username += str(secrets.randbelow(9000) + 1000)

    user = User.objects.create_user(
        username=username, email=email, password=password,
        first_name=request.POST.get("first_name", ""), last_name=request.POST.get("company", ""),
    )
    AgentSettings.objects.create(user=user)
    UserProfile.objects.update_or_create(
        user=user,
        defaults={"country": country, "language": DEFAULT_LANGUAGE, "language_chosen": False},
    )
    request.session.pop("signup_verified_email", None)
    login(request, user)
    response = JsonResponse({
        "success": True,
        "message": tr("Account created"),
        "redirect": f"/{country}/dashboard/",
    })
    set_pref_cookies(response, country, DEFAULT_LANGUAGE)
    return response


@login_required
def update_channel(request, channel_id):
    if request.method != "POST":
        return JsonResponse({"success": False}, status=405)
    ch = get_object_or_404(EmailChannel, id=channel_id, user=request.user)
    ch.email = request.POST.get("email", ch.email)
    password = request.POST.get("app_password")
    if password:
        ch.app_password = password
    ch.save()
    return JsonResponse({"success": True})


def _revoke_google_token(channel):
    token = channel.refresh_token or channel.access_token
    if channel.provider != "gmail_api" or not token:
        return
    try:
        import requests
        requests.post("https://oauth2.googleapis.com/revoke", params={"token": token}, timeout=5)
    except Exception:
        logger.warning("Could not revoke Google token for %s", channel.email)


@login_required
def delete_channel(request, channel_id):
    if request.method != "POST":
        return JsonResponse({"deleted": False}, status=405)
    ch = EmailChannel.objects.filter(id=channel_id, user=request.user).first()
    if not ch:
        return JsonResponse({"deleted": False, "message": tr("Connection not found")}, status=404)
    _revoke_google_token(ch)
    ch.delete()
    return JsonResponse({"deleted": True})


@login_required
def delete_instagram_channel(request, channel_id):
    if request.method != "POST":
        return JsonResponse({"deleted": False}, status=405)
    deleted, _ = InstagramChannel.objects.filter(id=channel_id, user=request.user).delete()
    if not deleted:
        return JsonResponse({"deleted": False, "message": tr("Connection not found")}, status=404)
    return JsonResponse({"deleted": True})


def send_login_otp(request):
    if request.method != "POST":
        return JsonResponse({"success": False})
    email = (request.POST.get("email") or "").strip().lower()
    if not email:
        return JsonResponse({"success": False, "message": tr("Email required")})
    if not User.objects.filter(email__iexact=email).exists():
        return JsonResponse({"success": False, "message": tr("Account not found")})
    err = _issue_otp(email, "Your Hameeda Login OTP")
    if err:
        return JsonResponse({"success": False, "message": err})
    return JsonResponse({"success": True})


def verify_login_otp(request):
    if request.method != "POST":
        return JsonResponse({"success": False})
    email = (request.POST.get("email") or "").strip().lower()
    ok, message = _check_otp(email, request.POST.get("otp"))
    if not ok:
        return JsonResponse({"success": False, "message": message})
    user = User.objects.filter(email__iexact=email).first()
    if not user:
        return JsonResponse({"success": False, "message": tr("Account not found")})
    login(request, user)
    return JsonResponse({"success": True})


@login_required
def connect_instagram(request):
    if _already_connected(request, InstagramChannel, "Instagram"):
        return redirect("connections")
    return render(request, "dashboard/connect_instagram.html")

@login_required
def instagram_connection_success(request):
    username = request.session.pop("connected_instagram_username", None)
    if not username:
        ch = InstagramChannel.objects.filter(user=request.user).order_by("-connected_at").first()
        username = ch.username if ch else ""

    return render(
        request,
        "dashboard/instagram_connection_success.html",
        {
            "instagram_username": username
        }
    )



def login_with_password(request):
    if request.method == "POST":
        email = (request.POST.get("email") or "").strip()
        password = request.POST.get("password") or ""
        user = None
        if email and password:
            candidates = list(User.objects.filter(email__iexact=email, is_active=True).order_by("id")[:5])
            for cand in candidates:
                user = authenticate(request, username=cand.username, password=password)
                if user is not None:
                    break
            if not candidates:
                from django.contrib.auth.hashers import make_password
                make_password(password)
        if user is not None:
            login(request, user)
            return redirect("dashboard")
        else:
            messages.error(request, tr("Invalid email or password"))

    return render(request, "auth/login_with_password.html")


def to_int(value):
    try:
        if value in [None, "", "None"]:
            return None
        return int(float(value))
    except ValueError:
        return None


def to_decimal(value, max_digits=15, decimal_places=2):
    from decimal import Decimal, InvalidOperation
    if value is None:
        return None
    text = re.sub(r"[,\s₹$€£]|AED|INR|Rs\.?", "", str(value), flags=re.IGNORECASE)
    if text.lower() in ("", "none", "nan", "null"):
        return None
    try:
        d = Decimal(text)
    except InvalidOperation:
        return None
    if not d.is_finite():
        return None
    q = Decimal(1).scaleb(-decimal_places)
    try:
        d = d.quantize(q)
    except InvalidOperation:
        return None
    if abs(d) >= Decimal(10) ** (max_digits - decimal_places):
        return None
    return d


def to_bool(value):
    return str(value).lower() in ["true", "1", "yes"]

import csv
from io import TextIOWrapper

from django.contrib.auth.decorators import login_required

from .models import Property


@login_required
def upload_property_csv(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST request required'}, status=400)

    csv_file = request.FILES.get('file')
    if csv_file and csv_file.size > 20 * 1024 * 1024:
        return JsonResponse({'error': 'CSV larger than 20 MB'}, status=400)
    if not csv_file or not csv_file.name.lower().endswith('.csv'):
        return JsonResponse({'error': 'CSV file required'}, status=400)

    BATCH = 1000
    VALID_TYPES = {c[0] for c in Property.PROPERTY_TYPE_CHOICES}
    VALID_LISTING = {c[0] for c in Property.LISTING_TYPE_CHOICES}
    VALID_STATUS = {c[0] for c in Property.STATUS_CHOICES}

    file_data = TextIOWrapper(csv_file.file, encoding='utf-8-sig', newline='')
    reader = csv.DictReader(file_data)

    def clean(row, key, default=''):
        val = (row.get(key) or '').strip()
        return default if val.lower() in ('', 'none', 'nan', 'null') else val

    batch, created, skipped, new_ids = [], 0, [], []
    from hameeda.billing.quotas import QuotaExceeded, limits_for
    from hameeda.core.tenancy import org_for_user
    room = None
    try:
        from django.conf import settings as _settings
        if getattr(_settings, "BILLING_ENFORCE", False):
            room = max(0, limits_for(org_for_user(request.user))["properties"] - Property.objects.filter(owner=request.user).count())
    except QuotaExceeded:
        room = 0

    def safe_url(value):
        from django.core.exceptions import ValidationError

        from hameeda.core.validators import validate_public_url
        if not value:
            return None
        try:
            validate_public_url(value)
        except ValidationError:
            raise ValueError('image_url must be a public http(s) link')
        return value[:200]

    def flush():
        nonlocal batch, created
        if batch:
            objs = Property.objects.bulk_create(batch, batch_size=BATCH)
            new_ids.extend(o.pk for o in objs if o.pk)
            created += len(batch)
            batch = []

    for line_no, row in enumerate(reader, start=2):
        try:
            title = clean(row, 'title')
            price = to_decimal(clean(row, 'price', None))
            if not title or price is None:
                raise ValueError('title and a valid price (max 13 digits) are required')

            ptype = clean(row, 'property_type', 'apartment').lower()
            ltype = clean(row, 'listing_type', 'sale').lower()
            status = clean(row, 'status', 'available').lower()

            batch.append(Property(
                owner=request.user,
                title=title[:255],
                description=clean(row, 'description'),
                price=price,
                price_per_sqft=to_decimal(clean(row, 'price_per_sqft', None), max_digits=10),
                property_type=ptype if ptype in VALID_TYPES else 'apartment',
                listing_type=ltype if ltype in VALID_LISTING else 'sale',
                status=status if status in VALID_STATUS else 'available',
                area_sqft=to_int(clean(row, 'area_sqft', None)) or 0,
                bedrooms=to_int(clean(row, 'bedrooms', None)),
                bathrooms=to_int(clean(row, 'bathrooms', None)),
                parking_spaces=to_int(clean(row, 'parking_spaces', None)) or 0,
                address=clean(row, 'address'),
                city=clean(row, 'city')[:100],
                state=clean(row, 'state')[:100],
                country=clean(row, 'country', 'India')[:100],
                pincode=clean(row, 'pincode')[:10],
                image_url=safe_url(clean(row, 'image_url', None)),
                gallery_urls=clean(row, 'gallery_urls').replace('|', '\n'),
                amenities=clean(row, 'amenities'),
                frontage_ft=to_decimal(clean(row, 'frontage_ft', None), max_digits=7, decimal_places=1),
                floor=clean(row, 'floor')[:20],
                contact_phone=clean(row, 'contact_phone')[:40],
                is_featured=to_bool(row.get('is_featured')),
            ))
        except (ValueError, TypeError) as exc:
            skipped.append({'line': line_no, 'reason': str(exc)})
            continue
        if room is not None and created + len(batch) > room:
            batch.pop()
            skipped.append({'line': line_no, 'reason': 'plan listing limit reached'})
            break
        if len(batch) >= BATCH:
            flush()
    flush()
    if new_ids:
        from django.db import transaction as _tx

        from hameeda.ai.tasks import after_bulk_import
        owner_id = request.user.pk
        _tx.on_commit(lambda: after_bulk_import.delay(owner_id, list(new_ids)))

    return JsonResponse({
        'message': f'{created} properties uploaded successfully',
        'created': created,
        'skipped': len(skipped),
        'skipped_examples': skipped[:10],
    })


@login_required
def get_properties(request):
    from django.db.models import CharField
    from django.db.models.functions import Cast
    properties = (
        Property.objects.filter(owner=request.user)
        .defer('price', 'price_per_sqft')
        .annotate(price_txt=Cast('price', output_field=CharField()))
        .prefetch_related('images')
        .order_by('-created_at')[:500]
    )

    data = [
        {
            'uuid': str(p.uuid),
            'title': p.title,
            'city': p.city,
            'price': p.price_txt,
            'property_type': p.property_type,
            'status': p.status,
            'image': p.cover_url(),
        }
        for p in properties
    ]

    response = JsonResponse(data, safe=False)
    response["X-Total-Count"] = str(Property.objects.filter(owner=request.user).count())
    return response


@login_required
@require_POST
def delete_properties(request):
    import uuid as _uuid
    qs = Property.objects.filter(owner=request.user)
    if request.POST.get('all') == '1':
        deleted, _ = qs.delete()
        return JsonResponse({'deleted': deleted})

    ids = []
    for raw in request.POST.getlist('uuids'):
        try:
            ids.append(_uuid.UUID(raw))
        except (ValueError, AttributeError, TypeError):
            continue
    if not ids:
        return JsonResponse({'deleted': 0, 'message': tr('Nothing selected')}, status=400)
    deleted = 0
    for i in range(0, len(ids), 500):
        n, _ = qs.filter(uuid__in=ids[i:i + 500]).delete()
        deleted += n
    return JsonResponse({'deleted': deleted})


@login_required
def upload_csv(request):
    return render(request, "dashboard/properties.html")


from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404

from .models import PropertyEnquiry, WhatsAppChannel

_AMENITY_ICONS = [
    ("lift", "fa-elevator"), ("elevator", "fa-elevator"),
    ("balcon", "fa-door-open"), ("terrace", "fa-umbrella-beach"),
    ("cctv", "fa-video"), ("camera", "fa-video"), ("security", "fa-shield-halved"),
    ("parking", "fa-square-parking"),
    ("street", "fa-lightbulb"), ("light", "fa-lightbulb"),
    ("rain", "fa-cloud-rain"),
    ("water", "fa-faucet-drip"),
    ("power", "fa-bolt"), ("backup", "fa-bolt"), ("generator", "fa-bolt"),
    ("fire", "fa-fire-extinguisher"),
    ("garden", "fa-tree"),
    ("gym", "fa-dumbbell"), ("pool", "fa-person-swimming"),
    ("club", "fa-people-roof"), ("wifi", "fa-wifi"), ("internet", "fa-wifi"),
    ("air cond", "fa-snowflake"), ("a/c", "fa-snowflake"),
]


def _inr_group(n):
    n = int(round(n))
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    return ("-" if n < 0 else "") + s


def _price_display(prop):
    amount = float(prop.price or 0)
    if prop.listing_type == "rent":
        return f"₹{_inr_group(amount)} / month"
    if amount >= 1e7:
        return "₹" + f"{amount / 1e7:.2f}".rstrip("0").rstrip(".") + " Cr"
    if amount >= 1e5:
        return "₹" + f"{amount / 1e5:.2f}".rstrip("0").rstrip(".") + " Lakh"
    return f"₹{_inr_group(amount)}"


def _phone_digits(raw, country="india"):
    d = re.sub(r"\D", "", raw or "")
    if len(d) == 10 and (country or "").strip().lower() == "india":
        d = "91" + d
    return d


def _split_list(text):
    return [x.strip() for x in re.split(r"[,\n]+", text or "") if x.strip()]


def _agent_contact(prop):
    raw = prop.contact_phone
    if not raw and prop.owner_id:
        ch = (WhatsAppChannel.objects.filter(user_id=prop.owner_id, active=True)
              .exclude(display_phone_number="").order_by("-connected_at").first())
        raw = ch.display_phone_number if ch else ""
    return _phone_digits(raw, prop.country)


def property_detail(request, uuid):
    property_obj = get_object_or_404(Property.objects.select_related("owner").prefetch_related("images"), uuid=uuid)
    owner = property_obj.owner

    seen = request.session.get("seen_props", [])
    if str(uuid) not in seen and not (request.user.is_authenticated and request.user.pk == property_obj.owner_id):
        Property.objects.filter(pk=property_obj.pk).update(view_count=F("view_count") + 1)
        property_obj.view_count += 1
        request.session["seen_props"] = (seen + [str(uuid)])[-50:]

    photos = property_obj.photo_urls()
    og_image = request.build_absolute_uri(photos[0]) if photos else ""

    amenities = []
    for name in _split_list(property_obj.amenities):
        low = name.lower()
        icon = next((ic for kw, ic in _AMENITY_ICONS if kw in low), "fa-check")
        amenities.append({"name": name, "icon": icon})

    place = ", ".join(x for x in [property_obj.address, property_obj.city, property_obj.state, property_obj.pincode] if x)
    phone = _agent_contact(property_obj)
    agent_name = (owner.get_full_name() or owner.username) if owner else "Agent"
    kind = property_obj.get_property_type_display()
    deal = "Rent" if property_obj.listing_type == "rent" else "Sale"

    context = {
        'property': property_obj,
        'owner': owner,
        'agent_name': agent_name,
        'agent_initial': (agent_name[:1] or "A").upper(),
        'price_display': _price_display(property_obj),
        'photos': photos,
        'og_image': og_image,
        'amenities': amenities,
        'place': place,
        'map_src': ("https://maps.google.com/maps?q=" + quote(place) + "&z=16&output=embed") if place else "",
        'phone': phone,
        'wa_link': (f"https://wa.me/{phone}?text=" + quote(f"Hi, I'm interested in {property_obj.title} ({request.build_absolute_uri()})")) if phone else "",
        'tel_link': f"tel:+{phone}" if phone else "",
        'type_chip': f"{kind} · For {deal}",
        'show_views': property_obj.view_count > 0,
        'monthly_payment': calculate_monthly_payment(property_obj) if property_obj.listing_type == 'sale' else None,
        'similar_properties': Property.objects.filter(
            owner=owner,
            city=property_obj.city,
            property_type=property_obj.property_type
        ).exclude(uuid=uuid).prefetch_related("images")[:3]
    }
    return render(request, 'dashboard/property_details.html', context)


@require_POST
def property_enquiry(request, uuid):
    prop = get_object_or_404(Property.objects.select_related("owner"), uuid=uuid)

    if request.POST.get("website"):
        return JsonResponse({"ok": True})

    stamps = [t for t in request.session.get("enq_times", []) if t > time.time() - 3600]
    if len(stamps) >= 5:
        return JsonResponse({"ok": False, "error": tr("Too many requests. Please try again later.")}, status=429)

    name = (request.POST.get("name") or "").strip()[:120]
    whatsapp = (request.POST.get("whatsapp") or "").strip()[:30]
    email = (request.POST.get("email") or "").strip()[:254]
    message = (request.POST.get("message") or "").strip()[:2000]

    if not name:
        return JsonResponse({"ok": False, "field": "name", "error": tr("Please enter your name.")}, status=400)
    if not 7 <= len(re.sub(r"\D", "", whatsapp)) <= 15:
        return JsonResponse({"ok": False, "field": "whatsapp", "error": tr("Enter a valid WhatsApp number.")}, status=400)
    if email:
        try:
            validate_email(email)
        except ValidationError:
            return JsonResponse({"ok": False, "field": "email", "error": tr("Enter a valid email address.")}, status=400)

    PropertyEnquiry.objects.create(property=prop, name=name, whatsapp=whatsapp, email=email, message=message)
    request.session["enq_times"] = stamps + [time.time()]

    if prop.owner and prop.owner.email:
        try:
            send_mail(
                subject=f"New call-back request: {prop.title}",
                message=f"{name} asked for a call back about {prop.title}.\n\nWhatsApp: {whatsapp}\n"
                        f"Email: {email or '-'}\nMessage: {message or '-'}",
                from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
                recipient_list=[prop.owner.email],
                fail_silently=True,
            )
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            pass
    return JsonResponse({"ok": True})


def calculate_monthly_payment(property_obj, down_payment_percent=20, interest_rate=7.5, years=30):
    try:
        loan_amount = float(property_obj.price) * (1 - down_payment_percent / 100)
        monthly_rate = interest_rate / 100 / 12
        num_payments = years * 12
        
        if monthly_rate == 0:
            return loan_amount / num_payments
        
        monthly_payment = loan_amount * (monthly_rate * (1 + monthly_rate) ** num_payments) / \
                         ((1 + monthly_rate) ** num_payments - 1)
        
        return round(monthly_payment, 2)
    except (TypeError, ValueError, ZeroDivisionError, OverflowError):
        _log.debug("suppressed %s", "error", exc_info=True)
        return None
    


@login_required
def addons_view(request):
    return render(request, "dashboard/addons.html")


from django.contrib.auth.decorators import login_required


@login_required
def conversation_detail(request, conv_id):
    email_channels = EmailChannel.objects.filter(user=request.user)
    ig_channels = InstagramChannel.objects.filter(user=request.user, active=True)
    
    conversation = get_object_or_404(
        Conversation,
        id=conv_id,
        **{
            'email_channel__in': email_channels
        } if request.GET.get('platform') == 'email' else {
            'instagram_channel__in': ig_channels
        } if request.GET.get('platform') == 'instagram' else {}
    )
    
    conversation = get_object_or_404(
        Conversation,
        Q(platform="email", email_channel__in=email_channels) |
        Q(platform="instagram", instagram_channel__in=ig_channels),
        id=conv_id
    )
    
    if conversation.platform == "email":
        messages = conversation.messages.order_by("timestamp")
    else:
        messages = conversation.ig_messages.order_by("timestamp")
    
    history = [
        {
            "role": "assistant" if m.sender == "agent" else "user",
            "content": m.body
        }
        for m in messages
    ]
    
    lead_status = analyze_lead_status(history, request.user) if history else "Cold"
    
    if conversation.platform == "email":
        contact_name = conversation.sender
        contact_initial = conversation.sender[0].upper() if conversation.sender else "?"
    else:
        contact_name = conversation.display_name
        contact_initial = contact_name[0].upper() if contact_name else "?"
    
    total_messages = messages.count()
    
    response_times = []
    customer_messages = [m for m in messages if m.sender == "customer"]
    agent_messages = [m for m in messages if m.sender == "agent"]
    
    for i, cust_msg in enumerate(customer_messages):
        next_agent = None
        for agent_msg in agent_messages:
            if agent_msg.timestamp > cust_msg.timestamp:
                next_agent = agent_msg
                break
        
        if next_agent:
            response_time = (next_agent.timestamp - cust_msg.timestamp).total_seconds() / 60
            response_times.append(response_time)
    
    avg_response_time = f"{int(sum(response_times) / len(response_times))}m" if response_times else "N/A"
    
    if messages.exists():
        first_msg = messages.first()
        last_msg = messages.last()
        duration = (last_msg.timestamp - first_msg.timestamp).days
        if duration == 0:
            conversation_duration = "Today"
        elif duration == 1:
            conversation_duration = "1 day"
        else:
            conversation_duration = f"{duration} days"
    else:
        conversation_duration = "N/A"
    
    if messages.exists() and duration > 0:
        engagement_score = f"{total_messages // max(duration, 1)}/day"
    else:
        engagement_score = f"{total_messages}"
    
    ai_summary = generate_conversation_summary(history, conversation.platform)
    
    timeline = []
    if messages.exists():
        first_message = messages.first()
        timeline.append({
            "title": "Conversation started",
            "description": f"First message received via {conversation.platform}",
            "time": first_message.timestamp
        })
        
        if messages.count() >= 5:
            fifth_message = list(messages)[4]
            timeline.append({
                "title": "Active engagement",
                "description": "Conversation showing strong engagement",
                "time": fifth_message.timestamp
            })
        
        last_message = messages.last()
        if last_message.sender == "agent":
            timeline.append({
                "title": "Latest response",
                "description": "AI assistant sent a response",
                "time": last_message.timestamp
            })
    
    tags = []
    if lead_status:
        tags.append(lead_status)
    if conversation.platform == "email":
        tags.append("Email")
    else:
        tags.append("Instagram")
    
    all_text = " ".join([m.body.lower() for m in messages])
    if "property" in all_text or "house" in all_text or "apartment" in all_text:
        tags.append("Property Inquiry")
    if "price" in all_text or "cost" in all_text:
        tags.append("Pricing")
    if "urgent" in all_text or "asap" in all_text:
        tags.append("Urgent")
    
    context = {
        "conversation": conversation,
        "messages": messages,
        "contact_name": contact_name,
        "contact_initial": contact_initial,
        "lead_status": lead_status,
        "avg_response_time": avg_response_time,
        "conversation_duration": conversation_duration,
        "engagement_score": engagement_score,
        "ai_summary": ai_summary,
        "timeline": timeline,
        "tags": tags,
    }
    
    return render(request, "dashboard/conversation_detail.html", context)


def generate_conversation_summary(history, platform):
    if not history:
        return "No messages in this conversation yet."
    
    message_count = len(history)
    user_messages = [h for h in history if h["role"] == "user"]
    
    if message_count == 1:
        return "Initial inquiry received. Awaiting response."
    elif message_count <= 3:
        return f"Early stage conversation with {len(user_messages)} customer message(s). Building rapport and understanding needs."
    elif message_count <= 7:
        return f"Active conversation with {len(user_messages)} customer messages. Discussing details and answering questions."
    else:
        return f"Extended conversation with {len(user_messages)} customer messages. Deep engagement showing strong interest."
    


import logging

from django.contrib.auth.decorators import login_required
from googleapiclient.discovery import build

from .integrations import google_flow

logger = logging.getLogger(__name__)


@login_required
def connect_gmail(request):
    if _already_connected(request, EmailChannel, "Email"):
        return redirect("connections")
    try:
        flow = google_flow()
    except RuntimeError as exc:
        logger.error("Gmail connect: %s", exc)
        return render(request, "dashboard/gmail_success.html", {"error": str(exc)}, status=500)

    auth_url, state = flow.authorization_url(
        access_type="offline", prompt="consent", include_granted_scopes="true"
    )
    request.session["gmail_oauth_state"] = state
    request.session["gmail_code_verifier"] = flow.code_verifier
    return redirect(auth_url)


@login_required
def gmail_callback(request):
    state = request.session.pop("gmail_oauth_state", None)
    verifier = request.session.pop("gmail_code_verifier", None)
    if not state or request.GET.get("state") != state:
        messages.error(request, "Session expired or invalid state. Please connect Gmail again.")
        return redirect("connections")
    if request.GET.get("error"):
        messages.error(request, f"Google authorization failed: {request.GET['error']}")
        return redirect("connections")

    flow = google_flow(state=state)
    flow.code_verifier = verifier
    try:
        flow.fetch_token(
            authorization_response=f"{settings.GOOGLE_REDIRECT_URI}?{request.META.get('QUERY_STRING', '')}"
        )
    except Exception:
        logger.exception("Gmail token exchange failed")
        messages.error(request, "Could not complete Google sign-in. Please try again.")
        return redirect("connections")

    creds = flow.credentials
    if not creds.refresh_token:
        messages.error(request, "Google did not return a refresh token. Remove the app at "
                                "myaccount.google.com/permissions and connect again.")
        return redirect("connections")

    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    email = service.users().getProfile(userId="me").execute()["emailAddress"].lower()

    if EmailChannel.objects.filter(user=request.user).exclude(email=email, provider="gmail_api").exists():
        messages.info(request, tr("Email is already connected. Delete it first to connect a different account."))
        return redirect("connections")

    channel, created = EmailChannel.objects.update_or_create(
        user=request.user, email=email, provider="gmail_api",
        defaults={
            "access_token": creds.token,
            "refresh_token": creds.refresh_token,
            "token_expiry": timezone.make_aware(creds.expiry, dt_timezone.utc) if creds.expiry else None,
            "active": True,
            "connected_at": timezone.now(),
        },
    )
    logger.info("Gmail connected: %s created=%s", email, created)
    return redirect("gmail_success")


@login_required
def gmail_success(request):
    ch = EmailChannel.objects.filter(user=request.user, provider="gmail_api").order_by("-connected_at").first()
    return render(request, "dashboard/gmail_success.html", {"gmail_email": ch.email if ch else ""})


from django.contrib.auth.decorators import login_required


@login_required
def save_calendar_url(request):
    agent, _ = AgentSettings.objects.get_or_create(user=request.user)

    if request.method == 'POST':
        url = request.POST.get('calendar_url', '').strip()
        agent.calendar_url = url
        agent.save()
        messages.success(request, 'Calendar link saved!')
        return redirect('save_calendar_url')

    return render(request, 'dashboard/calendar_url.html', {'agent': agent})
    
    
    
    

from .forms import PropertyListingForm, SearchForm
from .models import PropertyListing

_log = logging.getLogger(__name__)


def _my_listings(request):
    qs = PropertyListing.objects.filter(owner=request.user)
    if request.user.is_superuser:
        qs = PropertyListing.objects.filter(Q(owner=request.user) | Q(owner__isnull=True))
    return qs


@login_required
def listing_list(request):
    form = SearchForm(request.GET or None)
    listings = _my_listings(request)
    searched = False
    if form.is_valid():
        ptype = form.cleaned_data.get('property_type')
        cost_min = form.cleaned_data.get('cost_min')
        cost_max = form.cleaned_data.get('cost_max')
        location = form.cleaned_data.get('location')
        if ptype:
            listings = listings.filter(property_type=ptype)
            searched = True
        if cost_min is not None:
            listings = listings.filter(expected_rate__gte=cost_min)
            searched = True
        if cost_max is not None:
            listings = listings.filter(expected_rate__lte=cost_max)
            searched = True
        if location:
            listings = listings.filter(Q(location__icontains=location) | Q(address__icontains=location))
            searched = True
    return render(request, 'listings/list.html', {'listings': listings, 'form': form, 'searched': searched})


@login_required
def listing_add(request):
    if request.method == 'POST':
        form = PropertyListingForm(request.POST)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.owner = request.user
            obj.save()
            from hameeda.core.audit import record
            record("intake_listing.create", org=getattr(request, "org", None), actor=request.user, target=obj, request=request)
            return redirect('listing_list')
    else:
        form = PropertyListingForm()
    return render(request, 'listings/form.html', {'form': form, 'title': 'Add Property Listing'})


@login_required
def listing_detail(request, pk):
    listing = get_object_or_404(_my_listings(request), pk=pk)
    return render(request, 'listings/detail.html', {'listing': listing})


@login_required
def listing_edit(request, pk):
    listing = get_object_or_404(_my_listings(request), pk=pk)
    if request.method == 'POST':
        form = PropertyListingForm(request.POST, instance=listing)
        if form.is_valid():
            form.save()
            return redirect('listing_detail', pk=pk)
    else:
        form = PropertyListingForm(instance=listing)
    return render(request, 'listings/form.html', {'form': form, 'title': 'Edit Listing'})


@login_required
def listing_delete(request, pk):
    listing = get_object_or_404(_my_listings(request), pk=pk)
    if request.method == 'POST':
        from hameeda.core.audit import record
        record("intake_listing.delete", org=getattr(request, "org", None), actor=request.user, target=listing, request=request)
        listing.delete()
        return redirect('listing_list')
    return render(request, 'listings/confirm_delete.html', {'listing': listing})


def _safe_next(request, value):
    value = value or "/"
    if not value.startswith("/") or value.startswith("//") or not url_has_allowed_host_and_scheme(value, allowed_hosts=None):
        return "/"
    first, _sep, rest = value.lstrip("/").partition("/")
    if first in COUNTRIES:
        value = "/" + rest
    return value


@require_POST
def set_preferences(request):
    profile = getattr(request, "profile", None)
    country = (request.POST.get("country") or request.country).strip().lower()
    if not is_valid_country(country):
        return JsonResponse({"success": False, "message": tr("Invalid country")}, status=400)

    allowed = languages_for(country)
    current_lang = profile.language if profile else request.LANGUAGE_CODE
    lang = (request.POST.get("language") or "").strip().lower()

    if lang:
        if lang not in allowed:
            return JsonResponse({"success": False, "message": tr("Invalid language for this country")}, status=400)
        chosen = True
    elif current_lang in allowed:
        lang, chosen = current_lang, (profile.language_chosen if profile else True)
    else:
        lang, chosen = DEFAULT_LANGUAGE, False

    if profile:
        profile.country, profile.language, profile.language_chosen = country, lang, chosen
        profile.save(update_fields=["country", "language", "language_chosen"])

    response = JsonResponse({
        "success": True,
        "redirect": f"/{country}{_safe_next(request, request.POST.get('next'))}",
    })
    set_pref_cookies(response, country, lang)
    return response


@login_required
def account_settings(request):
    user = request.user
    display_name = (user.first_name or user.username or "?").strip() or "?"
    return render(request, "dashboard/settings.html", {"display_name": display_name})