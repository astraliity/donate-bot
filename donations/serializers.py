from rest_framework import serializers

from streamers.models import StreamerProfile
from .models import Donation


class CreateDonationSerializer(serializers.Serializer):
    """
    Создание доната — от донатера (без авторизации).
    Принимает slug стримера, имя, сумму, сообщение.
    """

    streamer_slug = serializers.SlugField()
    donor_name = serializers.CharField(max_length=100, default='Аноним')
    amount = serializers.DecimalField(max_digits=10, decimal_places=2)
    message = serializers.CharField(max_length=500, required=False, default='')

    def validate_streamer_slug(self, value):
        try:
            streamer = StreamerProfile.objects.get(slug=value, is_active=True)
        except StreamerProfile.DoesNotExist:
            raise serializers.ValidationError('Стример не найден или неактивен')
        return streamer

    def validate(self, data):
        streamer = data['streamer_slug']
        if data['amount'] < streamer.min_donation_amount:
            raise serializers.ValidationError({
                'amount': f'Минимальная сумма доната: {streamer.min_donation_amount}',
            })
        return data

    def create(self, validated_data):
        streamer = validated_data['streamer_slug']
        return Donation.objects.create(
            streamer=streamer,
            donor_name=validated_data['donor_name'],
            amount=validated_data['amount'],
            message=validated_data.get('message', ''),
        )


class DonationSerializer(serializers.ModelSerializer):
    """Донат — для отображения (история, ответ после создания)."""

    streamer_slug = serializers.CharField(source='streamer.slug', read_only=True)

    class Meta:
        model = Donation
        fields = (
            'id',
            'streamer_slug',
            'donor_name',
            'amount',
            'currency',
            'message',
            'status',
            'created_at',
            'completed_at',
        )
