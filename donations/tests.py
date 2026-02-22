import json
import uuid
from decimal import Decimal
from unittest.mock import patch
from django.test import TestCase, override_settings
from django.contrib.auth.models import User
from rest_framework.test import APIClient
from rest_framework import status

from streamers.models import StreamerProfile
from .models import Donation


class CreateDonationTest(TestCase):
    """Тесты создания доната."""

    def setUp(self):
        self.client = APIClient()
        # Создаём стримера напрямую
        self.user = User.objects.create_user('streamer1', password='pass123')
        self.streamer = StreamerProfile.objects.create(
            user=self.user,
            display_name='Test Streamer',
            slug='streamer1',
            min_donation_amount=Decimal('10.00'),
        )

    def test_create_donation(self):
        """Создание доната → статус PENDING."""
        response = self.client.post('/api/donations/', {
            'streamer_slug': 'streamer1',
            'donor_name': 'Фанат',
            'amount': '100.00',
            'message': 'Крутой стрим!',
        })
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['status'], 'PENDING')
        self.assertIn('confirm_url', response.data)
        # Проверяем в БД
        donation = Donation.objects.get(id=response.data['id'])
        self.assertEqual(donation.donor_name, 'Фанат')
        self.assertEqual(donation.amount, Decimal('100.00'))

    def test_create_donation_anonymous(self):
        """Донат без имени → 'Аноним'."""
        response = self.client.post('/api/donations/', {
            'streamer_slug': 'streamer1',
            'amount': '50.00',
        })
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        donation = Donation.objects.get(id=response.data['id'])
        self.assertEqual(donation.donor_name, 'Аноним')

    def test_create_donation_below_minimum(self):
        """Сумма ниже минимума → 400."""
        response = self.client.post('/api/donations/', {
            'streamer_slug': 'streamer1',
            'amount': '5.00',
        })
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_donation_nonexistent_streamer(self):
        """Несуществующий стример → 400."""
        response = self.client.post('/api/donations/', {
            'streamer_slug': 'nonexistent',
            'amount': '100.00',
        })
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_donation_inactive_streamer(self):
        """Неактивный стример → 400."""
        self.streamer.is_active = False
        self.streamer.save()
        response = self.client.post('/api/donations/', {
            'streamer_slug': 'streamer1',
            'amount': '100.00',
        })
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class ConfirmDonationTest(TestCase):
    """Тесты подтверждения (mock-оплаты) доната."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user('streamer1', password='pass123')
        self.streamer = StreamerProfile.objects.create(
            user=self.user,
            display_name='Test Streamer',
            slug='streamer1',
        )
        self.donation = Donation.objects.create(
            streamer=self.streamer,
            donor_name='Тестер',
            amount=Decimal('200.00'),
        )
        # Мокаем Celery .delay() — Redis не запущен локально
        self.patcher = patch('donations.tasks.send_donation_notification.delay')
        self.mock_delay = self.patcher.start()

    def tearDown(self):
        self.patcher.stop()

    def test_confirm_donation(self):
        """Подтверждение → статус COMPLETED, completed_at заполнен."""
        url = f'/api/donations/{self.donation.id}/confirm/'
        response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], 'COMPLETED')
        self.assertIsNotNone(response.data['completed_at'])

    def test_confirm_already_completed(self):
        """Повторное подтверждение → 400."""
        url = f'/api/donations/{self.donation.id}/confirm/'
        self.client.post(url)
        response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_confirm_nonexistent(self):
        """Несуществующий донат → 404."""
        url = '/api/donations/00000000-0000-0000-0000-000000000000/confirm/'
        response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class DonationHistoryTest(TestCase):
    """Тесты истории донатов."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user('streamer1', password='pass123')
        self.streamer = StreamerProfile.objects.create(
            user=self.user,
            display_name='Test Streamer',
            slug='streamer1',
        )
        # JWT
        from rest_framework_simplejwt.tokens import RefreshToken
        token = RefreshToken.for_user(self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token.access_token}')
        # Создаём донаты
        from django.utils import timezone
        for i in range(3):
            Donation.objects.create(
                streamer=self.streamer,
                donor_name=f'Fan{i}',
                amount=Decimal(f'{(i + 1) * 100}.00'),
                status='COMPLETED',
                completed_at=timezone.now(),
            )
        # PENDING донат — не должен попадать в историю
        Donation.objects.create(
            streamer=self.streamer,
            donor_name='Pending',
            amount=Decimal('50.00'),
            status='PENDING',
        )

    def test_history_returns_only_completed(self):
        """История показывает только COMPLETED донаты."""
        response = self.client.get('/api/donations/history/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 3)

    def test_history_requires_auth(self):
        """Без токена → 401."""
        self.client.credentials()
        response = self.client.get('/api/donations/history/')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class DonationStatsTest(TestCase):
    """Тесты статистики донатов."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user('streamer1', password='pass123')
        self.streamer = StreamerProfile.objects.create(
            user=self.user,
            display_name='Test Streamer',
            slug='streamer1',
        )
        from rest_framework_simplejwt.tokens import RefreshToken
        token = RefreshToken.for_user(self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token.access_token}')

    def test_stats_empty(self):
        """Пустая статистика → нули."""
        response = self.client.get('/api/donations/stats/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['total_amount'], '0.00')
        self.assertEqual(response.data['total_count'], 0)

    def test_stats_with_donations(self):
        """Статистика считает правильно."""
        from django.utils import timezone
        Donation.objects.create(
            streamer=self.streamer,
            donor_name='Fan1',
            amount=Decimal('100.00'),
            status='COMPLETED',
            completed_at=timezone.now(),
        )
        Donation.objects.create(
            streamer=self.streamer,
            donor_name='Fan2',
            amount=Decimal('200.00'),
            status='COMPLETED',
            completed_at=timezone.now(),
        )
        response = self.client.get('/api/donations/stats/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['total_amount'], '300.00')
        self.assertEqual(response.data['total_count'], 2)
        self.assertEqual(len(response.data['top_donors']), 2)

    def test_stats_top_donors_sorted(self):
        """Top donors отсортированы по убыванию суммы."""
        from django.utils import timezone
        now = timezone.now()
        # Fan1 = 100, Fan2 = 300 (должен быть первым)
        Donation.objects.create(
            streamer=self.streamer, donor_name='Fan1',
            amount=Decimal('100.00'), status='COMPLETED', completed_at=now,
        )
        Donation.objects.create(
            streamer=self.streamer, donor_name='Fan2',
            amount=Decimal('300.00'), status='COMPLETED', completed_at=now,
        )
        response = self.client.get('/api/donations/stats/')
        top = response.data['top_donors']
        self.assertEqual(top[0]['donor_name'], 'Fan2')
        self.assertEqual(top[0]['total'], '300.00')


class CeleryTaskTest(TestCase):
    """Тесты Celery-задач (синхронно, без брокера)."""

    def setUp(self):
        self.user = User.objects.create_user('streamer1', password='pass123')
        self.streamer = StreamerProfile.objects.create(
            user=self.user,
            display_name='Test Streamer',
            slug='streamer1',
        )

    def test_notification_task_runs(self):
        """Task выполняется для существующего доната."""
        from donations.tasks import send_donation_notification
        donation = Donation.objects.create(
            streamer=self.streamer,
            donor_name='Fan',
            amount=Decimal('100.00'),
            status='COMPLETED',
        )
        # Вызываем синхронно (без .delay)
        result = send_donation_notification(str(donation.id))
        # Не должно быть исключений
        self.assertIsNone(result)

    def test_notification_task_nonexistent(self):
        """Task для несуществующего доната — логирует ошибку, не падает."""
        from donations.tasks import send_donation_notification
        result = send_donation_notification('00000000-0000-0000-0000-000000000000')
        self.assertIsNone(result)

    def test_confirm_triggers_task(self):
        """Подтверждение доната вызывает Celery task."""
        donation = Donation.objects.create(
            streamer=self.streamer,
            donor_name='Fan',
            amount=Decimal('100.00'),
        )
        with patch('donations.tasks.send_donation_notification.delay') as mock_delay:
            from donations.services import confirm_donation
            confirm_donation(donation)
            mock_delay.assert_called_once_with(str(donation.id))


# =============================================
# Тесты платёжной системы (YooKassa integration)
# =============================================


class PaymentGatewayTest(TestCase):
    """Тесты абстракции платёжного шлюза."""

    def test_mock_gateway_creates_payment(self):
        """MockGateway создаёт платёж с mock_ ID."""
        from donations.payment_gateways import MockGateway
        gateway = MockGateway()
        result = gateway.create_payment(
            amount=Decimal('100.00'),
            currency='RUB',
            description='Тест',
            idempotency_key=str(uuid.uuid4()),
            return_url='http://localhost/',
        )
        self.assertTrue(result.payment_id.startswith('mock_'))
        self.assertIn('mock-confirm', result.payment_url)
        self.assertEqual(result.status, 'pending')

    def test_mock_gateway_signature_always_valid(self):
        """MockGateway всегда принимает подпись (dev-режим)."""
        from donations.payment_gateways import MockGateway
        gateway = MockGateway()
        self.assertTrue(gateway.verify_webhook_signature(b'any', 'any'))

    def test_get_payment_gateway_default_mock(self):
        """По умолчанию возвращается MockGateway."""
        from donations.payment_gateways import get_payment_gateway, MockGateway
        gateway = get_payment_gateway()
        self.assertIsInstance(gateway, MockGateway)

    @override_settings(
        PAYMENT_GATEWAY='yookassa',
        YOOKASSA_SHOP_ID='test',
        YOOKASSA_SECRET_KEY='test',
        YOOKASSA_WEBHOOK_SECRET='test',
    )
    def test_get_payment_gateway_yookassa(self):
        """С PAYMENT_GATEWAY=yookassa возвращается YooKassaGateway."""
        from donations.payment_gateways import get_payment_gateway, YooKassaGateway
        gateway = get_payment_gateway()
        self.assertIsInstance(gateway, YooKassaGateway)


class CreatePaymentServiceTest(TestCase):
    """Тесты сервиса создания платежа."""

    def setUp(self):
        self.user = User.objects.create_user('streamer1', password='pass123')
        self.streamer = StreamerProfile.objects.create(
            user=self.user, display_name='Test', slug='streamer1',
        )

    def test_create_payment_fills_fields(self):
        """create_payment_for_donation заполняет payment_id и payment_url."""
        from donations.services import create_payment_for_donation
        donation = Donation.objects.create(
            streamer=self.streamer, donor_name='Fan', amount=Decimal('100.00'),
        )
        result = create_payment_for_donation(donation)
        self.assertTrue(result.payment_id.startswith('mock_'))
        self.assertIn('mock-confirm', result.payment_url)

    def test_idempotency_key_unique(self):
        """Каждый донат имеет уникальный idempotency_key."""
        d1 = Donation.objects.create(
            streamer=self.streamer, donor_name='Fan1', amount=Decimal('100.00'),
        )
        d2 = Donation.objects.create(
            streamer=self.streamer, donor_name='Fan2', amount=Decimal('200.00'),
        )
        self.assertNotEqual(d1.idempotency_key, d2.idempotency_key)


class WebhookTest(TestCase):
    """Тесты webhook-эндпоинта."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user('streamer1', password='pass123')
        self.streamer = StreamerProfile.objects.create(
            user=self.user, display_name='Test', slug='streamer1',
        )
        self.donation = Donation.objects.create(
            streamer=self.streamer,
            donor_name='Тестер',
            amount=Decimal('200.00'),
            payment_id='mock_test123',
        )
        self.patcher = patch('donations.tasks.send_donation_notification.delay')
        self.mock_delay = self.patcher.start()

    def tearDown(self):
        self.patcher.stop()

    def test_webhook_confirms_donation(self):
        """Webhook payment.succeeded → донат COMPLETED."""
        payload = {
            'event': 'payment.succeeded',
            'object': {'id': 'mock_test123'},
        }
        response = self.client.post(
            '/api/webhooks/yookassa/',
            data=json.dumps(payload),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.donation.refresh_from_db()
        self.assertEqual(self.donation.status, 'COMPLETED')

    def test_webhook_idempotent(self):
        """Повторный webhook → 'already_completed', не ошибка."""
        payload = {
            'event': 'payment.succeeded',
            'object': {'id': 'mock_test123'},
        }
        self.client.post(
            '/api/webhooks/yookassa/',
            data=json.dumps(payload),
            content_type='application/json',
        )
        response = self.client.post(
            '/api/webhooks/yookassa/',
            data=json.dumps(payload),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], 'already_completed')

    def test_webhook_unknown_payment_id(self):
        """Webhook с неизвестным payment_id → 404."""
        payload = {
            'event': 'payment.succeeded',
            'object': {'id': 'unknown_id'},
        }
        response = self.client.post(
            '/api/webhooks/yookassa/',
            data=json.dumps(payload),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_webhook_ignores_other_events(self):
        """Webhook с другим event → ignored."""
        payload = {
            'event': 'payment.canceled',
            'object': {'id': 'mock_test123'},
        }
        response = self.client.post(
            '/api/webhooks/yookassa/',
            data=json.dumps(payload),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], 'ignored')


@override_settings(DEBUG=True)
class MockConfirmTest(TestCase):
    """Тесты mock-подтверждения оплаты."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user('streamer1', password='pass123')
        self.streamer = StreamerProfile.objects.create(
            user=self.user, display_name='Test', slug='streamer1',
        )
        self.donation = Donation.objects.create(
            streamer=self.streamer,
            donor_name='Тестер',
            amount=Decimal('200.00'),
            payment_id='mock_abc123',
        )
        self.patcher = patch('donations.tasks.send_donation_notification.delay')
        self.mock_delay = self.patcher.start()

    def tearDown(self):
        self.patcher.stop()

    def test_mock_confirm_works(self):
        """Mock-подтверждение → COMPLETED."""
        response = self.client.post('/api/donations/mock-confirm/mock_abc123/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.donation.refresh_from_db()
        self.assertEqual(self.donation.status, 'COMPLETED')

    def test_mock_confirm_nonexistent(self):
        """Несуществующий payment_id → 404."""
        response = self.client.post('/api/donations/mock-confirm/nonexistent/')
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
