"""WebSocket URL routing — аналог urls.py для WebSocket."""
from django.urls import re_path

from . import consumers

websocket_urlpatterns = [
    re_path(
        r'ws/donations/(?P<streamer_slug>[\w-]+)/$',
        consumers.DonationConsumer.as_asgi(),
    ),
]
