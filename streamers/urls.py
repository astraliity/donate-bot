from django.urls import path

from .views import RegisterView, ProfileView, StreamerPublicView, TelegramLinkView

urlpatterns = [
    path('register/', RegisterView.as_view(), name='register'),
    path('streamers/me/', ProfileView.as_view(), name='profile'),
    path('streamers/me/telegram-link/', TelegramLinkView.as_view(), name='telegram_link'),
    path(
        'streamers/<slug:slug>/public/',
        StreamerPublicView.as_view(),
        name='streamer_public',
    ),
]
