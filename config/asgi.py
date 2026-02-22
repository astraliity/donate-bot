"""
ASGI config — точка входа для HTTP + WebSocket.

ASGI = Asynchronous Server Gateway Interface.
В отличие от WSGI (синхронный), ASGI поддерживает:
  - HTTP запросы (обычный Django)
  - WebSocket соединения (Django Channels)
  - Фоновые задачи

ProtocolTypeRouter — роутер по протоколу:
  'http'      → обычный Django
  'websocket' → Django Channels consumers
"""
import os
from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

# Django ASGI application (HTTP)
django_asgi_app = get_asgi_application()

from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack
from notifications.routing import websocket_urlpatterns

application = ProtocolTypeRouter({
    'http': django_asgi_app,
    'websocket': AuthMiddlewareStack(
        URLRouter(websocket_urlpatterns)
    ),
})
