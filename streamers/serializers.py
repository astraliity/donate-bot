from django.contrib.auth.models import User
from rest_framework import serializers
from rest_framework_simplejwt.tokens import RefreshToken

from .models import StreamerProfile


class RegisterSerializer(serializers.ModelSerializer):
    """
    Регистрация: создаёт User + StreamerProfile.
    Возвращает JWT-токены сразу.
    """

    password = serializers.CharField(write_only=True, min_length=6)
    display_name = serializers.CharField(max_length=100)

    class Meta:
        model = User
        fields = ('username', 'email', 'password', 'display_name')

    def create(self, validated_data):
        display_name = validated_data.pop('display_name')
        user = User.objects.create_user(
            username=validated_data['username'],
            email=validated_data.get('email', ''),
            password=validated_data['password'],
        )
        StreamerProfile.objects.create(
            user=user,
            display_name=display_name,
        )
        return user

    def to_representation(self, instance):
        refresh = RefreshToken.for_user(instance)
        return {
            'id': instance.id,
            'username': instance.username,
            'display_name': instance.streamer_profile.display_name,
            'slug': instance.streamer_profile.slug,
            'refresh': str(refresh),
            'access': str(refresh.access_token),
        }


class StreamerProfileSerializer(serializers.ModelSerializer):
    """Профиль стримера — для GET /api/streamers/me/."""

    username = serializers.CharField(source='user.username', read_only=True)
    donation_url = serializers.SerializerMethodField()

    class Meta:
        model = StreamerProfile
        fields = (
            'id',
            'username',
            'display_name',
            'slug',
            'donation_url',
            'telegram_chat_id',
            'min_donation_amount',
            'is_active',
            'created_at',
        )
        read_only_fields = ('id', 'slug', 'telegram_chat_id', 'created_at')

    def get_donation_url(self, obj):
        request = self.context.get('request')
        if request:
            return request.build_absolute_uri(f'/donate/{obj.slug}/')
        return f'/donate/{obj.slug}/'


class StreamerPublicSerializer(serializers.ModelSerializer):
    """Публичная инфо стримера — для страницы доната (без auth)."""

    class Meta:
        model = StreamerProfile
        fields = (
            'display_name',
            'slug',
            'min_donation_amount',
            'is_active',
        )
