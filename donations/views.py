import json
import logging
from decimal import Decimal as D

from django.db.models import Sum, Count, Value, DecimalField
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Donation
from .serializers import CreateDonationSerializer, DonationSerializer
from .services import confirm_donation, create_payment_for_donation
from .payment_gateways import get_payment_gateway

logger = logging.getLogger(__name__)


class CreateDonationView(APIView):
    """
    POST /api/donations/
    Создать донат (без авторизации — донатер не регистрируется).
    """

    permission_classes = [AllowAny]
    authentication_classes = []  # Публичный endpoint — без CSRF

    def post(self, request):
        serializer = CreateDonationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        donation = serializer.save()

        # Создаём платёж в шлюзе (mock или YooKassa)
        return_url = request.build_absolute_uri(f'/donate/{donation.streamer.slug}/')
        donation = create_payment_for_donation(donation, return_url=return_url)

        return Response(
            {
                'id': str(donation.id),
                'status': donation.status,
                'amount': str(donation.amount),
                'currency': donation.currency,
                'payment_url': donation.payment_url,
                'confirm_url': f'/api/donations/{donation.id}/confirm/',
            },
            status=status.HTTP_201_CREATED,
        )


class ConfirmDonationView(APIView):
    """
    POST /api/donations/<uuid>/confirm/
    Mock-подтверждение оплаты.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request, donation_id):
        try:
            donation = Donation.objects.get(id=donation_id)
        except Donation.DoesNotExist:
            return Response(
                {'error': 'Донат не найден'},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            donation = confirm_donation(donation)
        except ValueError as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(DonationSerializer(donation).data)


class DonationHistoryView(ListAPIView):
    """
    GET /api/donations/history/
    История донатов стримера (только COMPLETED). С пагинацией.
    """

    serializer_class = DonationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Donation.objects.filter(
            streamer=self.request.user.streamer_profile,
            status='COMPLETED',
        ).select_related('streamer')


class DonationStatsView(APIView):
    """
    GET /api/donations/stats/
    Статистика стримера: сумма, количество, топ донатеров, последние.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        streamer = request.user.streamer_profile
        completed = Donation.objects.filter(
            streamer=streamer,
            status='COMPLETED',
        )

        # Общая статистика
        totals = completed.aggregate(
            total_amount=Coalesce(Sum('amount'), Value(D('0')), output_field=DecimalField()),
            total_count=Count('id'),
        )

        # За сегодня
        today = timezone.now().date()
        today_stats = completed.filter(
            completed_at__date=today,
        ).aggregate(
            today_amount=Coalesce(Sum('amount'), Value(D('0')), output_field=DecimalField()),
            today_count=Count('id'),
        )

        # Топ-5 донатеров
        top_donors = (
            completed
            .values('donor_name')
            .annotate(
                total=Sum('amount'),
                count=Count('id'),
            )
            .order_by('-total')[:5]
        )

        # Последние 10 донатов
        recent = completed.order_by('-completed_at')[:10]

        def fmt(val):
            """Форматирование Decimal → строка с 2 знаками."""
            return f'{val:.2f}'

        return Response({
            'total_amount': fmt(totals['total_amount']),
            'total_count': totals['total_count'],
            'today_amount': fmt(today_stats['today_amount']),
            'today_count': today_stats['today_count'],
            'top_donors': [
                {
                    'donor_name': d['donor_name'],
                    'total': fmt(d['total']),
                    'count': d['count'],
                }
                for d in top_donors
            ],
            'recent': DonationSerializer(recent, many=True).data,
        })


@method_decorator(csrf_exempt, name='dispatch')
class YooKassaWebhookView(APIView):
    """
    POST /api/webhooks/yookassa/
    Webhook от YooKassa (или mock-шлюза).

    Безопасность:
    - CSRF отключён (внешний сервер, не браузер)
    - HMAC-подпись проверяется через gateway.verify_webhook_signature()
    - Сумма берётся из БД, НЕ из webhook (never trust external data)
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        # 1. Проверяем подпись
        gateway = get_payment_gateway()
        signature = request.headers.get('X-Webhook-Signature', '')
        if not gateway.verify_webhook_signature(request.body, signature):
            logger.warning('Webhook: невалидная подпись')
            return Response(
                {'error': 'Invalid signature'},
                status=status.HTTP_403_FORBIDDEN,
            )

        # 2. Парсим тело
        try:
            payload = json.loads(request.body)
        except json.JSONDecodeError:
            return Response(
                {'error': 'Invalid JSON'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 3. Обрабатываем payment.succeeded
        event_type = payload.get('event')
        if event_type != 'payment.succeeded':
            logger.info(f'Webhook: пропускаем событие {event_type}')
            return Response({'status': 'ignored'})

        payment_id = payload.get('object', {}).get('id')
        if not payment_id:
            return Response(
                {'error': 'Missing payment_id'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 4. Находим донат
        try:
            donation = Donation.objects.get(payment_id=payment_id)
        except Donation.DoesNotExist:
            logger.error(f'Webhook: донат с payment_id={payment_id} не найден')
            return Response(
                {'error': 'Donation not found'},
                status=status.HTTP_404_NOT_FOUND,
            )

        # 5. Идемпотентное подтверждение
        if donation.status == 'COMPLETED':
            return Response({'status': 'already_completed'})

        try:
            confirm_donation(donation)
        except ValueError:
            return Response({'status': 'already_processed'})

        logger.info(f'Webhook: донат {donation.id} подтверждён')
        return Response({'status': 'ok'})


class MockConfirmView(APIView):
    """
    POST /api/donations/mock-confirm/<payment_id>/
    Имитация оплаты в dev-режиме.

    Доступно ТОЛЬКО при DEBUG=True.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request, payment_id):
        from django.conf import settings as django_settings
        if not django_settings.DEBUG:
            return Response(
                {'error': 'Only available in DEBUG mode'},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            donation = Donation.objects.get(payment_id=payment_id)
        except Donation.DoesNotExist:
            return Response(
                {'error': 'Payment not found'},
                status=status.HTTP_404_NOT_FOUND,
            )

        if donation.status != 'PENDING':
            return Response(
                {'error': 'Already processed'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        confirm_donation(donation)
        return Response(DonationSerializer(donation).data)
