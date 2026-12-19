import logging
import secrets

import requests
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect

from .integrations import graph_get, graph_url, meta_oauth_url
from .models import InstagramChannel

logger = logging.getLogger(__name__)


@login_required
def connect_instagram(request):
    if InstagramChannel.objects.filter(user=request.user).exists():
        messages.info(request, "Instagram is already connected. Delete it first to connect a different account.")
        return redirect("connections")
    if not settings.META_APP_ID:
        messages.error(request, "META_APP_ID is not configured in .env")
        return redirect("connections")
    state = secrets.token_urlsafe(24)
    request.session["meta_oauth_state"] = state
    return redirect(meta_oauth_url(state))


def instagram_callback(request):

    def fail(reason):
        logger.error("Instagram connect failed: %s", reason)
        messages.error(request, reason)
        return redirect("connections")

    if request.GET.get("error"):
        return fail(request.GET.get("error_description", "Meta authorization was cancelled."))
    if not request.user.is_authenticated:
        return fail("Your login session expired during Instagram authorization. Please log in and try again.")

    expected_state = request.session.pop("meta_oauth_state", None)
    if not expected_state or request.GET.get("state") != expected_state:
        return fail("Invalid OAuth state. Please start the connection again.")

    code = request.GET.get("code")
    if not code:
        return fail("Meta did not return an authorization code.")

    try:
        token = graph_get(
            "oauth/access_token",
            client_id=settings.META_APP_ID,
            client_secret=settings.META_APP_SECRET,
            redirect_uri=settings.META_REDIRECT_URI,
            code=code,
        )
        if not token.get("access_token"):
            return fail(f"Token exchange failed: {token.get('error', {}).get('message', 'unknown error')}")

        long_lived = graph_get(
            "oauth/access_token",
            grant_type="fb_exchange_token",
            client_id=settings.META_APP_ID,
            client_secret=settings.META_APP_SECRET,
            fb_exchange_token=token["access_token"],
        )
        user_token = long_lived.get("access_token")
        if not user_token:
            return fail(f"Long-lived token exchange failed: {long_lived.get('error', {}).get('message', 'unknown error')}")

        pages = graph_get("me/accounts", fields="id,name,access_token", access_token=user_token)
        if not pages.get("data"):
            return fail(f"No Facebook Pages returned: {pages.get('error', {}).get('message', 'check Page permissions')}")

        selected = None
        for page in pages["data"]:
            page_id, page_token = page.get("id"), page.get("access_token")
            if not page_id or not page_token:
                continue
            ig = graph_get(page_id, fields="instagram_business_account", access_token=page_token)
            account = ig.get("instagram_business_account")
            logger.info("Instagram check: page=%s (%s) linked=%s", page.get("name"), page_id, bool(account))
            if account and account.get("id"):
                selected = (page_id, page_token, account["id"])
                break

        if not selected:
            return fail("No Instagram Professional account is linked to the Facebook Pages Meta returned.")

        page_id, page_token, ig_user_id = selected
        profile = graph_get(ig_user_id, fields="username", access_token=page_token)
        username = profile.get("username")
        if not username:
            return fail(f"Could not read Instagram username: {profile.get('error', {}).get('message', 'unknown error')}")

        try:
            sub = requests.post(
                graph_url(f"{page_id}/subscribed_apps"),
                params={"subscribed_fields": "messages", "access_token": page_token},
                timeout=20,
            )
            logger.info("Webhook subscription for page %s: %s %s", page_id, sub.status_code, sub.text[:200])
        except requests.RequestException:
            logger.exception("Could not subscribe page %s to webhooks (do it manually in Meta console)", page_id)

        if InstagramChannel.objects.filter(user=request.user).exclude(ig_user_id=ig_user_id).exists():
            return fail("Instagram is already connected. Delete it first to connect a different account.")

        channel, created = InstagramChannel.objects.update_or_create(
            user=request.user,
            ig_user_id=ig_user_id,
            defaults={"page_id": page_id, "access_token": page_token, "username": username, "active": True},
        )
        logger.info("Instagram connected: @%s page=%s created=%s", username, page_id, created)

        request.session["connected_instagram_username"] = username
        return redirect("instagram_connection_success")

    except requests.RequestException as exc:
        return fail(f"Meta API request failed: {exc}")
    except Exception as exc:
        logger.exception("Instagram callback crashed")
        return fail(f"Instagram connection failed: {exc}")
