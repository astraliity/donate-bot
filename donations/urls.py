from django.urls import path

from .views import (
    CreateDonationView,
    ConfirmDonationView,
    DonationHistoryView,
    DonationStatsView,
    YooKassaWebhookView,
    MockConfirmView,
)

urlpatterns = [
    path('donations/', CreateDonationView.as_view(), name='create_donation'),
    path(
        'donations/<uuid:donation_id>/confirm/',
        ConfirmDonationView.as_view(),
        name='confirm_donation',
    ),
    path('donations/history/', DonationHistoryView.as_view(), name='donation_history'),
    path('donations/stats/', DonationStatsView.as_view(), name='donation_stats'),
    # Webhook от YooKassa (или mock)
    path('webhooks/yookassa/', YooKassaWebhookView.as_view(), name='yookassa_webhook'),
    # Mock-подтверждение (только DEBUG)
    path(
        'donations/mock-confirm/<str:payment_id>/',
        MockConfirmView.as_view(),
        name='mock_confirm',
    ),
]
