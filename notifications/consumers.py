"""
WebSocket Consumer для real-time донатов.

Как работает:
  1. OBS overlay стримера подключается:  ws://host/ws/donations/<slug>/
  2. Consumer добавляет соединение в группу "donations_<slug>"
  3. При новом донате Celery task шлёт событие в эту группу
  4. Consumer пересылает JSON клиенту → overlay показывает анимацию

Ключевые понятия:
  - Channel Layer = Redis (транспорт между процессами)
  - Group = набор WebSocket соединений (все overlay одного стримера)
  - Consumer = обработчик WebSocket (аналог View для HTTP)
"""
import json
from channels.generic.websocket import AsyncWebsocketConsumer


class DonationConsumer(AsyncWebsocketConsumer):
    """WebSocket consumer для OBS overlay стримера."""

    async def connect(self):
        """Клиент подключился — добавляем в группу стримера."""
        self.streamer_slug = self.scope['url_route']['kwargs']['streamer_slug']
        self.group_name = f'donations_{self.streamer_slug}'

        # Добавить в группу (через Redis channel layer)
        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name,
        )
        await self.accept()

    async def disconnect(self, close_code):
        """Клиент отключился — убираем из группы."""
        await self.channel_layer.group_discard(
            self.group_name,
            self.channel_name,
        )

    async def donation_alert(self, event):
        """
        Обработчик события donation_alert.

        Вызывается когда Celery task делает:
            channel_layer.group_send('donations_slug', {
                'type': 'donation_alert',
                'donor_name': ...,
                ...
            })

        'type': 'donation_alert' → Django Channels вызывает метод donation_alert()
        (точки заменяются на подчёркивания).
        """
        await self.send(text_data=json.dumps({
            'type': 'donation',
            'donor_name': event['donor_name'],
            'amount': event['amount'],
            'message': event['message'],
            'currency': event['currency'],
        }))
