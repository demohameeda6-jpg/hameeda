from django.urls import path

from . import views

urlpatterns = [
    path("hooks/v2/whatsapp/", views.whatsapp_webhook, name="hooks_whatsapp"),
    path("hooks/v2/instagram/", views.instagram_webhook, name="hooks_instagram"),
    path("hooks/v2/gmail/", views.gmail_push, name="hooks_gmail"),
    path("hooks/v2/status/", views.channel_status, name="hooks_status"),
]
