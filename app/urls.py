from django.urls import path, re_path

from app import (
    legal_pages,
    views,
    views_agent,
    views_app,
    views_booking,
    views_properties,
    views_trust,
)

urlpatterns = [

    path('', views.index, name="index"),


    path("login/", views.login_view, name="login"),
    path("login/send-otp/", views.send_login_otp),
    path("login/verify-otp/", views.verify_login_otp),
    path("login/password/", views.login_with_password, name="login_with_password"),

    path('logout/', views.logout_view, name="logout"),
    path('connections/', views_app.connections, name="connections"),
    path('conversations/', views_app.conversations, name="conversations"),
    path('analytics/', views_app.analytics, name="analytics"),
    path('api/live/', views_app.api_live, name="api_live"),
    path('api/conversations/', views_app.api_conversations, name="api_conversations"),
    path('preferences/', views.set_preferences, name="set_preferences"),
    path('settings/', views.account_settings, name="account_settings"),
    path('dashboard/', views_app.overview, name="dashboard"),
    path("signup/", views.signup_step1, name="signup_step1"),
    path("signup/send-otp/", views.send_signup_otp, name="send_signup_otp"),
    path("signup/verify-otp/", views.verify_signup_otp, name="verify_signup_otp"),
    path("signup/complete/", views.complete_signup, name="complete_signup"),

    path("ai/", views.ai_customization, name="ai_customization"),

    path('connect-email/', views.connect_email, name="connect_email"),
    path('save-email-channel/', views.save_email_channel, name="save_email_channel"),

    path('inbox/', views.inbox, name="inbox"),

    path("ai-settings/", views.ai_settings_view, name="ai_settings"),

    path("channels/update/<int:channel_id>/", views.update_channel),
    path("channels/delete/<int:channel_id>/", views.delete_channel, name="delete_channel"),
    path("channels/instagram/delete/<int:channel_id>/", views.delete_instagram_channel, name="delete_instagram_channel"),

    path("connect/instagram/account", views.connect_instagram, name="connect_instagramlink"),
    path("instagram/connection/success/", views.instagram_connection_success, name="instagram_connection_success"),

    path('upload-properties/', views.upload_property_csv, name='upload_properties'),
    path('get-properties/', views.get_properties, name='get_properties'),
    path('delete-properties/', views.delete_properties, name='delete_properties'),
    path('upload/csv/', views.upload_csv, name='upload_csv_file'),
    path('view/<uuid:uuid>/', views.property_detail, name='property_detail'),
    path('view/<uuid:uuid>/enquiry/', views.property_enquiry, name='property_enquiry'),

    path('my-profile/', views_agent.agent_profile_edit, name='agent_profile_edit'),
    path('my-profile/review/<int:review_id>/', views_agent.agent_review_moderate, name='agent_review_moderate'),
    path('agent/<slug:slug>/', views_agent.agent_short, name='agent_short'),
    path('agent/<slug:slug>/review/', views_agent.agent_review, name='agent_review'),
    path('agent/<slug:state>/<slug:city>/<slug:slug>/', views_agent.agent_profile, name='agent_profile'),

    path('addons/', views.addons_view, name='addons_view'),
    path('property/add/', views_properties.property_form, name='property_add'),
    path('property/<uuid:uuid>/edit/', views_properties.property_form, name='property_edit'),
    
    path('conversation/<int:conv_id>/', views_app.thread_page, name='conversation_view'),
    path('api/conversation/<int:conv_id>/', views_app.api_thread, name='api_thread'),
    path('api/conversation/<int:conv_id>/send/', views_app.api_send, name='api_send'),
    path('api/conversations/delete/', views_app.api_delete_conversations, name='api_delete_conversations'),
    path('api/ai/test/', views_app.api_ai_test, name='api_ai_test'),
    path('api/conversation/<int:conv_id>/ai/', views_trust.api_conversation_ai, name='api_conversation_ai'),
    path('api/conversation/<int:conv_id>/correct/', views_trust.api_correct_reply, name='api_correct_reply'),
    path('corrections/', views_trust.corrections_page, name='corrections'),
    path('api/corrections/<int:correction_id>/', views_trust.api_correction_action, name='api_correction_action'),
    path('listings/review/', views_trust.listing_review, name='listing_review'),
    path('api/listings/review/', views_trust.api_listing_review, name='api_listing_review'),
    path('properties-template.csv', views_app.property_template_csv, name='property_template_csv'),
    path("gmail/connect/", views.connect_gmail, name="connect_gmail"),
    path("gmail/callback/", views_booking.google_callback, name="gmail_callback"),
    path("gmail/success/", views.gmail_success, name="gmail_success"),
    
    
    path('settings/calendar/', views_booking.calendar_page, name='save_calendar_url'),
    path('calendar/connect/', views_booking.calendar_connect, name='calendar_connect'),
    path('calendar/disconnect/', views_booking.calendar_disconnect, name='calendar_disconnect'),

    path('bookings/', views_booking.bookings_page, name='bookings'),
    path('api/bookings/', views_booking.api_bookings, name='api_bookings'),
    path('api/bookings/<int:booking_id>/', views_booking.api_booking_action, name='api_booking_action'),
    


    path('propertyform/', views.listing_list, name='listing_list'),
    path('propertyform/add/', views.listing_add, name='listing_add'),
    path('propertyform/<int:pk>/', views.listing_detail, name='listing_detail'),
    path('propertyform/<int:pk>/edit/', views.listing_edit, name='listing_edit'),
    path('propertyform/<int:pk>/delete/', views.listing_delete, name='listing_delete'),
    path("about/", legal_pages.about, name="about"),
    path("privacy-policy/", legal_pages.privacy_policy, name="privacy_policy"),
    path("terms/", legal_pages.terms_of_service, name="terms_of_service"),
    path("contact/", legal_pages.contact, name="contact"),
    path("data-deletion/", legal_pages.data_deletion, name="data_deletion"),
    path("cookies/", legal_pages.cookie_policy, name="cookie_policy"),


]

from .views_instagram import connect_instagram, instagram_callback

urlpatterns += [
    path("instagram/connect/", connect_instagram, name="connect_instagram"),
    path("instagram/callback/", instagram_callback, name="instagram_callback"),
]


from hameeda.channels.views import instagram_webhook

urlpatterns += [
    path("webhooks/instagram", instagram_webhook, name="instagram_webhook"),
   
]


from hameeda.channels.views import whatsapp_webhook

from .views_whatsapp import delete_whatsapp_channel, whatsapp_complete, whatsapp_manual

urlpatterns += [
    path("whatsapp/complete/", whatsapp_complete, name="whatsapp_complete"),
    path("whatsapp/manual/", whatsapp_manual, name="whatsapp_manual"),
    path("channels/whatsapp/delete/<int:channel_id>/", delete_whatsapp_channel, name="delete_whatsapp_channel"),
    re_path(r"^webhooks/whatsapp/?$", whatsapp_webhook, name="whatsapp_webhook"),
]


from .views_calculators import (
    calculators_category,
    calculators_detail,
    calculators_index,
)

urlpatterns += [
    path("calculators/", calculators_index, name="calculators_index"),
    path("calculators/<slug:cat>/", calculators_category, name="calculators_category"),
    path("calculators/<slug:cat>/<slug:slug>/", calculators_detail, name="calculators_detail"),
]
