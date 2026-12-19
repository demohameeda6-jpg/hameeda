from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter(trailing_slash=True)
router.register("properties", views.PropertyViewSet, basename="api-properties")
router.register("conversations", views.ConversationViewSet, basename="api-conversations")
router.register("handovers", views.HandoverViewSet, basename="api-handovers")
router.register("bookings", views.BookingViewSet, basename="api-bookings")

urlpatterns = [
    path("api/v1/", include(router.urls)),
    path("api/v1/usage/", views.usage, name="api-usage"),
    path("api/v1/ai/test/", views.test_chat, name="api-ai-test"),
    path("api/v1/ai/models/", views.models_health, name="api-ai-models"),
]
