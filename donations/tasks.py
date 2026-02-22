"""
Celery-задачи для обработки донатов.

Задача → Redis (брокер) → Celery Worker → выполнение.

send_donation_notification — оркестратор:
  1. Получает донат из БД
  2. Если у стримера привязан Telegram — шлёт уведомление
  3. (Этап 6) Отправляет WebSocket push в OBS overlay
"""
import logging
from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task
def send_donation_notification(donation_id):
    """
    Фоновая задача: отправить уведомления о новом донате.

    Вызывается из services.py после подтверждения оплаты.
    """
    from donations.models import Donation

    try:
        donation = Donation.objects.select_related('streamer').get(id=donation_id)
    except Donation.DoesNotExist:
        logger.error(f'Donation {donation_id} not found')
        return

    streamer = donation.streamer
    logger.info(
        f'Notification: {donation.donor_name} → {streamer.display_name} '
        f'({donation.amount} {donation.currency})'
    )

    # 1. Telegram-уведомление
    if streamer.telegram_chat_id:
        send_telegram_message.delay(
            chat_id=streamer.telegram_chat_id,
            text=(
                f'💰 Новый донат!\n'
                f'От: {donation.donor_name}\n'
                f'Сумма: {donation.amount} {donation.currency}\n'
                f'Сообщение: {donation.message or "—"}'
            ),
        )

    # 2. WebSocket push → OBS overlay
    try:
        from channels.layers import get_channel_layer
        from asgiref.sync import async_to_sync

        channel_layer = get_channel_layer()
        if channel_layer:
            async_to_sync(channel_layer.group_send)(
                f'donations_{streamer.slug}',
                {
                    'type': 'donation_alert',
                    'donor_name': donation.donor_name,
                    'amount': str(donation.amount),
                    'message': donation.message or '',
                    'currency': donation.currency,
                },
            )
            logger.info(f'WebSocket push sent to donations_{streamer.slug}')
    except Exception as e:
        logger.warning(f'WebSocket push failed: {e}')


@shared_task(
    bind=True,
    max_retries=3,
    default_retry_delay=5,
)
def send_telegram_message(self, chat_id, text):
    """
    Отправка сообщения в Telegram.

    bind=True — получаем self для вызова self.retry()
    max_retries=3 — максимум 3 попытки
    default_retry_delay=5 — 5 секунд между попытками
    """
    import httpx
    from django.conf import settings

    if not settings.TELEGRAM_BOT_TOKEN:
        logger.warning('TELEGRAM_BOT_TOKEN not set, skipping')
        return

    url = f'https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage'
    try:
        response = httpx.post(url, json={
            'chat_id': chat_id,
            'text': text,
            'parse_mode': 'HTML',
        }, timeout=10)
        response.raise_for_status()
        logger.info(f'Telegram message sent to chat_id={chat_id}')
    except httpx.HTTPError as exc:
        logger.error(f'Telegram API error: {exc}')
        raise self.retry(exc=exc)
