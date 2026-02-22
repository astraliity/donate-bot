from decimal import Decimal as D
from django.db.models import Sum, Count, Value, DecimalField
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Donation
from .serializers import CreateDonationSerializer, DonationSerializer
from .services import confirm_donation


class CreateDonationView(APIView):
    """
    POST /api/donations/
    Создать донат (без авторизации — донатер не регистрируется).
    """

    permission_classes = [AllowAny]

    def post(self, request):
        serializer = CreateDonationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        donation = serializer.save()
        return Response(
            {
                'id': str(donation.id),
                'status': donation.status,
                'amount': str(donation.amount),
                'currency': donation.currency,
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
