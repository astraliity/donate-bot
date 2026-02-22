from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from django.test import TestCase
from django.contrib.auth.models import User
from django.utils import timezone
from asgiref.sync import async_to_sync

from streamers.models import StreamerProfile
from donations.models import Donation
from bot.handlers import get_streamer_by_chat_id, get_streamer_stats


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
