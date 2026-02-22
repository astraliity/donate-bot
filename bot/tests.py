from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from django.test import TestCase
from django.contrib.auth.models import User
from django.utils import timezone
from asgiref.sync import async_to_sync

from streamers.models import StreamerProfile
from donations.models import Donation
from bot.handlers import get_streamer_by_chat_id, get_streamer_stats
from bot.donate_conversation import (
    _get_streamer,
    _create_and_confirm_donation,
    _create_pending_donation,
    build_donate_conversation,
    ASK_STREAMER,
    ASK_AMOUNT,
    ASK_NAME,
    ASK_MESSAGE,
    CONFIRM,
    CHOOSE_PAYMENT,
)


class BotHelpersTest(TestCase):
    """Тесты вспомогательных функций бота."""

    def setUp(self):
        self.user = User.objects.create_user('streamer1', password='pass123')
        self.streamer = StreamerProfile.objects.create(
            user=self.user,
            display_name='Test Streamer',
            slug='streamer1',
            telegram_chat_id=123456789,
        )

    def test_get_streamer_by_chat_id(self):
        """Находит стримера по chat_id."""
        result = async_to_sync(get_streamer_by_chat_id)(123456789)
        self.assertEqual(result.slug, 'streamer1')

    def test_get_streamer_by_unknown_chat_id(self):
        """Не найден → None."""
        result = async_to_sync(get_streamer_by_chat_id)(999999999)
        self.assertIsNone(result)

    def test_get_streamer_stats_empty(self):
        """Пустая статистика."""
        stats = async_to_sync(get_streamer_stats)(self.streamer)
        self.assertEqual(stats['today_count'], 0)
        self.assertEqual(stats['all_count'], 0)

    def test_get_streamer_stats_with_donations(self):
        """Статистика с донатами."""
        Donation.objects.create(
            streamer=self.streamer,
            donor_name='Fan',
            amount=Decimal('500.00'),
            status='COMPLETED',
            completed_at=timezone.now(),
        )
        stats = async_to_sync(get_streamer_stats)(self.streamer)
        self.assertEqual(stats['all_count'], 1)
        self.assertEqual(stats['all_total'], Decimal('500.00'))


class RunBotCommandTest(TestCase):
    """Тесты management command run_bot."""

    def test_no_token_exits(self):
        """Без TELEGRAM_BOT_TOKEN — не запускается."""
        from django.core.management import call_command
        from io import StringIO
        err = StringIO()
        with self.settings(TELEGRAM_BOT_TOKEN=''):
            call_command('run_bot', stderr=err)
        self.assertIn('TELEGRAM_BOT_TOKEN', err.getvalue())


class DonateConversationHelpersTest(TestCase):
    """Тесты sync_to_async обёрток donate_conversation."""

    def setUp(self):
        self.user = User.objects.create_user('streamer2', password='pass123')
        self.streamer = StreamerProfile.objects.create(
            user=self.user,
            display_name='Test Streamer 2',
            slug='streamer2',
            min_donation_amount=Decimal('10.00'),
            telegram_chat_id=987654321,
        )

    def test_get_streamer_found(self):
        """Находит активного стримера по slug."""
        result = async_to_sync(_get_streamer)('streamer2')
        self.assertEqual(result.slug, 'streamer2')

    def test_get_streamer_not_found(self):
        """Несуществующий slug → None."""
        result = async_to_sync(_get_streamer)('nonexistent')
        self.assertIsNone(result)

    def test_get_streamer_inactive(self):
        """Неактивный стример → None."""
        self.streamer.is_active = False
        self.streamer.save()
        result = async_to_sync(_get_streamer)('streamer2')
        self.assertIsNone(result)

    @patch('donations.tasks.send_donation_notification.delay')
    def test_create_and_confirm_donation(self, mock_delay):
        """Создаёт донат со статусом COMPLETED."""
        donation = async_to_sync(_create_and_confirm_donation)(
            streamer=self.streamer,
            amount=Decimal('100.00'),
            donor_name='TestFan',
            message='Hello',
        )
        self.assertEqual(donation.status, 'COMPLETED')
        self.assertEqual(donation.donor_name, 'TestFan')
        self.assertEqual(donation.amount, Decimal('100.00'))
        self.assertEqual(donation.streamer, self.streamer)
        self.assertIsNotNone(donation.payment_id)
        mock_delay.assert_called_once()

    @patch('donations.tasks.send_donation_notification.delay')
    def test_create_donation_anonymous(self, mock_delay):
        """Анонимный донат без сообщения."""
        donation = async_to_sync(_create_and_confirm_donation)(
            streamer=self.streamer,
            amount=Decimal('50.00'),
            donor_name='Аноним',
            message='',
        )
        self.assertEqual(donation.donor_name, 'Аноним')
        self.assertEqual(donation.message, '')
        self.assertEqual(donation.status, 'COMPLETED')


class BuildDonateConversationTest(TestCase):
    """Тест структуры ConversationHandler."""

    def test_conversation_handler_structure(self):
        """Handler имеет 6 состояний, 1 entry point, 1 fallback."""
        from telegram.ext import ConversationHandler
        handler = build_donate_conversation()
        self.assertIsInstance(handler, ConversationHandler)
        self.assertEqual(len(handler.entry_points), 1)
        self.assertIn(ASK_STREAMER, handler.states)
        self.assertIn(ASK_AMOUNT, handler.states)
        self.assertIn(ASK_NAME, handler.states)
        self.assertIn(ASK_MESSAGE, handler.states)
        self.assertIn(CONFIRM, handler.states)
        self.assertIn(CHOOSE_PAYMENT, handler.states)
        self.assertEqual(len(handler.states), 6)
        self.assertEqual(len(handler.fallbacks), 1)


class CreatePendingDonationTest(TestCase):
    """Тесты _create_pending_donation — донат без подтверждения."""

    def setUp(self):
        self.user = User.objects.create_user('streamer3', password='pass123')
        self.streamer = StreamerProfile.objects.create(
            user=self.user,
            display_name='Test Streamer 3',
            slug='streamer3',
            min_donation_amount=Decimal('10.00'),
        )

    def test_creates_pending_donation(self):
        """Создаёт донат со статусом PENDING (не COMPLETED)."""
        donation = async_to_sync(_create_pending_donation)(
            streamer=self.streamer,
            amount=Decimal('100.00'),
            donor_name='StarsFan',
            message='Via Stars',
        )
        self.assertEqual(donation.status, 'PENDING')
        self.assertEqual(donation.donor_name, 'StarsFan')
        self.assertIsNotNone(donation.payment_id)
        self.assertIsNone(donation.completed_at)
