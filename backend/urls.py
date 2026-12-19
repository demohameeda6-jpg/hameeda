from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve as serve_media

from app.walkthrough import walkthrough_file
from hameeda.billing.razorpay import webhook as razorpay_webhook
from hameeda.core.health import healthz, metrics_view, readyz


def media(request, path):
    return serve_media(request, path, document_root=settings.MEDIA_ROOT)


admin.site.site_header = "Hameeda Platform"

urlpatterns = [
    path("healthz", healthz),
    path("readyz", readyz),
    path("metrics", metrics_view),
    path(settings.ADMIN_PATH, admin.site.urls),
    re_path(r"^media/(?P<path>(?!inbound/).*)$", media),
    path("walkthrough/<str:name>", walkthrough_file, name="walkthrough_file"),
    path("billing/razorpay/webhook/", razorpay_webhook, name="razorpay_webhook"),
    path("", include("hameeda.channels.urls")),
    path("", include("hameeda.api.urls")),
    path("", include("app.urls")),
]
