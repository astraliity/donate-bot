"""
Обработчики команд Telegram-бота.

python-telegram-bot — асинхронная библиотека.
Все обработчики — async def.

Команды:
  /start        — приветствие
  /start <token> — deep link привязка аккаунта (Этап 8)
  /link         — ссылка на страницу доната
  /stats        — статистика за сегодня
  /help         — помощь
"""
import logging

from django.db.models import Sum, Count
from django.utils import timezone
from asgiref.sync import sync_to_async
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

from streamers.models import StreamerProfile
from donations.models import Donation
from donations.services import confirm_donation

logger = logging.getLogger(__name__)


@sync_to_async
def get_streamer_by_chat_id(chat_id):
    """Найти стримера по telegram_chat_id."""
    try:
        return StreamerProfile.objects.get(telegram_chat_id=chat_id)
    except StreamerProfile.DoesNotExist:
        return None


@sync_to_async
def get_streamer_stats(streamer):
    """Статистика донатов за сегодня."""
    today = timezone.now().date()
    completed = Donation.objects.filter(
        streamer=streamer,
        status='COMPLETED',
    )
    today_qs = completed.filter(completed_at__date=today)
    today_stats = today_qs.aggregate(
        count=Count('id'),
        total=Sum('amount'),
    )
    all_stats = completed.aggregate(
        count=Count('id'),
        total=Sum('amount'),
    )
    return {
        'today_count': today_stats['count'] or 0,
        'today_total': today_stats['total'] or 0,
        'all_count': all_stats['count'] or 0,
        'all_total': all_stats['total'] or 0,
    }


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    /start — приветствие.
    /start <token> — deep link привязка (Этап 8).
    """
    args = context.args
    if args:
        # Deep link: донат → подсказка /donate slug
        if args[0].startswith('donate_'):
            slug = args[0].removeprefix('donate_')
            await update.message.reply_text(
                f'Чтобы отправить донат, введите:\n/donate {slug}'
            )
            return

        # Deep link: привязка аккаунта
        token = args[0]
        await _handle_linking(update, token)
        return

    await update.message.reply_text(
        'Привет! Я бот Donate Bot.\n\n'
        'Команды:\n'
        '/donate — отправить донат стримеру\n'
        '/link — ссылка на страницу доната\n'
        '/stats — статистика донатов\n'
        '/help — помощь\n\n'
        'Чтобы привязать аккаунт, используйте ссылку '
        'из личного кабинета.'
    )


async def link_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/link — показать ссылку на страницу доната."""
    chat_id = update.effective_chat.id
    streamer = await get_streamer_by_chat_id(chat_id)

    if not streamer:
        await update.message.reply_text(
            'Аккаунт не привязан.\n'
            'Используйте ссылку из личного кабинета для привязки.'
        )
        return

    await update.message.reply_text(
        f'Ваша ссылка для донатов:\n'
        f'/donate/{streamer.slug}/\n\n'
        f'Добавьте домен вашего сервера перед ссылкой.'
    )


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/stats — статистика донатов."""
    chat_id = update.effective_chat.id
    streamer = await get_streamer_by_chat_id(chat_id)

    if not streamer:
        await update.message.reply_text(
            'Аккаунт не привязан.\n'
            'Используйте ссылку из личного кабинета для привязки.'
        )
        return

    stats = await get_streamer_stats(streamer)
    await update.message.reply_text(
        f'Статистика {streamer.display_name}:\n\n'
        f'Сегодня:\n'
        f'  Донатов: {stats["today_count"]}\n'
        f'  Сумма: {stats["today_total"]} RUB\n\n'
        f'Всего:\n'
        f'  Донатов: {stats["all_count"]}\n'
        f'  Сумма: {stats["all_total"]} RUB'
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/help — помощь."""
    await start_command(update, context)


@sync_to_async
def _link_telegram(token_str, chat_id):
    """Привязать Telegram chat_id к стримеру по linking_token."""
    try:
        streamer = StreamerProfile.objects.get(telegram_linking_token=token_str)
    except (StreamerProfile.DoesNotExist, ValueError):
        return None
    streamer.telegram_chat_id = chat_id
    streamer.telegram_linking_token = None  # Одноразовый токен
    streamer.save(update_fields=['telegram_chat_id', 'telegram_linking_token'])
    return streamer


@sync_to_async
def _confirm_donation_by_id(donation_id):
    """Найти и подтвердить донат по ID."""
    donation = Donation.objects.select_related('streamer').get(id=donation_id)
    return confirm_donation(donation)


async def pre_checkout_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    PreCheckoutQuery — Telegram спрашивает: "подтвердить платёж?"
    Вызывается ПЕРЕД списанием Stars. Нужно ответить за 10 секунд.
    """
    query = update.pre_checkout_query
    payload = query.invoice_payload

    if not payload.startswith('stars_'):
        await query.answer(ok=False, error_message='Неизвестный платёж')
        return

    donation_id = payload.removeprefix('stars_')
    try:
        donation = await sync_to_async(
            Donation.objects.get
        )(id=donation_id, status='PENDING')
        await query.answer(ok=True)
    except Donation.DoesNotExist:
        await query.answer(ok=False, error_message='Донат не найден')


async def successful_payment_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    SuccessfulPayment — Stars списаны, подтверждаем донат.
    Вызывает confirm_donation() → Celery → уведомление стримеру.
    """
    payment = update.message.successful_payment
    payload = payment.invoice_payload

    if not payload.startswith('stars_'):
        return

    donation_id = payload.removeprefix('stars_')
    try:
        donation = await _confirm_donation_by_id(donation_id)
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    'Ещё раз',
                    callback_data=f'again_{donation.streamer.slug}',
                ),
                InlineKeyboardButton('Меню', callback_data='menu'),
            ],
        ])
        await update.message.reply_text(
            f'Донат отправлен!\n\n'
            f'{donation.donor_name} -> {donation.streamer.display_name}\n'
            f'Сумма: {payment.total_amount} Stars\n\n'
            f'Спасибо за поддержку!',
            reply_markup=keyboard,
        )
    except Exception as e:
        logger.error(f'Stars payment confirmation failed: {e}')
        await update.message.reply_text(
            'Платёж прошёл, но произошла ошибка обработки.\n'
            'Обратитесь к администратору.'
        )


async def again_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Кнопка 'Ещё раз' — подсказка /donate slug."""
    query = update.callback_query
    await query.answer()
    slug = query.data.removeprefix('again_')
    await query.message.reply_text(f'Отправьте:\n/donate {slug}')


async def menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Кнопка 'Меню' — показать список команд."""
    query = update.callback_query
    await query.answer()
    await query.message.reply_text(
        'Команды:\n'
        '/donate — отправить донат\n'
        '/link — ссылка на страницу доната\n'
        '/stats — статистика донатов\n'
        '/help — помощь'
    )


async def _handle_linking(update: Update, token: str):
    """Обработка deep link привязки — /start <token>."""
    chat_id = update.effective_chat.id
    streamer = await _link_telegram(token, chat_id)

    if streamer:
        await update.message.reply_text(
            f'Аккаунт "{streamer.display_name}" привязан!\n'
            f'Теперь вы будете получать уведомления о донатах здесь.'
        )
    else:
        await update.message.reply_text(
            'Неверный или устаревший токен привязки.\n'
            'Сгенерируйте новую ссылку в личном кабинете.'
        )
