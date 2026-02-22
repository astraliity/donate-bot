from django.urls import path

from .views import (
    CreateDonationView,
    ConfirmDonationView,
    DonationHistoryView,
    DonationStatsView,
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
]
