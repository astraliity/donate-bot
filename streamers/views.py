import uuid

from django.conf import settings
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import StreamerProfile
from .serializers import (
    RegisterSerializer,
    StreamerProfileSerializer,
    StreamerPublicSerializer,
)


class RegisterView(generics.CreateAPIView):
    """
    POST /api/auth/register/
    Регистрация стримера. Создаёт User + StreamerProfile.
    Возвращает JWT-токены сразу.
    """

    serializer_class = RegisterSerializer
    permission_classes = [AllowAny]


class ProfileView(generics.RetrieveUpdateAPIView):
    """
    GET/PATCH /api/streamers/me/
    Профиль текущего стримера.
    """

    serializer_class = StreamerProfileSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        return self.request.user.streamer_profile


class StreamerPublicView(generics.RetrieveAPIView):
    """
    GET /api/streamers/<slug>/public/
    Публичная информация о стримере (для страницы доната).
    """

    serializer_class = StreamerPublicSerializer
    permission_classes = [AllowAny]
    lookup_field = 'slug'
    queryset = StreamerProfile.objects.filter(is_active=True)


class TelegramLinkView(APIView):
    """
    POST /api/auth/streamers/me/telegram-link/
    Генерирует ссылку для привязки Telegram.

    Стример нажимает → получает ссылку t.me/bot?start=<token>
    → переходит в Telegram → бот привязывает chat_id.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        streamer = request.user.streamer_profile

        # Генерируем временный токен
        token = uuid.uuid4()
        streamer.telegram_linking_token = token
        streamer.save(update_fields=['telegram_linking_token'])

        bot_username = settings.TELEGRAM_BOT_USERNAME
        if bot_username:
            link = f'https://t.me/{bot_username}?start={token}'
        else:
            link = f'(бот не настроен) /start {token}'

        return Response({
            'linking_token': str(token),
            'telegram_link': link,
        })
