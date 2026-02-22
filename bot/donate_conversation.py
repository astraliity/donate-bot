"""
ConversationHandler для отправки доната через Telegram-бота.

Навигация:
  /donate [slug] → Сумма → Имя → Сообщение → Подтверждение → Оплата
  [Назад] на каждом шаге возвращает к предыдущему.
  /cancel — отмена на любом шаге.
"""
import logging
from decimal import Decimal, InvalidOperation

from asgiref.sync import sync_to_async
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice
from telegram.ext import (
    ContextTypes,
    ConversationHandler,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    filters,
)

from streamers.models import StreamerProfile
from donations.models import Donation
from donations.services import create_payment_for_donation, confirm_donation

logger = logging.getLogger(__name__)

# Состояния разговора
ASK_STREAMER, ASK_AMOUNT, ASK_NAME, ASK_MESSAGE, CONFIRM, CHOOSE_PAYMENT = range(6)


def _after_donate_keyboard(streamer_slug):
    """Клавиатура после успешного доната."""
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton('Ещё раз', callback_data=f'again_{streamer_slug}'),
            InlineKeyboardButton('Меню', callback_data='menu'),
        ],
    ])


# ── sync_to_async обёртки ──────────────────────────────────────

@sync_to_async
def _get_streamer(slug):
    """Найти активного стримера по slug."""
    try:
        return StreamerProfile.objects.get(slug=slug, is_active=True)
    except StreamerProfile.DoesNotExist:
        return None


@sync_to_async
def _create_pending_donation(streamer, amount, donor_name, message):
    """Создать донат (PENDING) + платёж через шлюз. Без confirm."""
    donation = Donation.objects.create(
        streamer=streamer,
        donor_name=donor_name,
        amount=amount,
        message=message,
    )
    donation = create_payment_for_donation(donation)
    return donation


@sync_to_async
def _create_and_confirm_donation(streamer, amount, donor_name, message):
    """Создать донат → платёж → подтвердить (для mock/карта)."""
    donation = Donation.objects.create(
        streamer=streamer,
        donor_name=donor_name,
        amount=amount,
        message=message,
    )
    donation = create_payment_for_donation(donation)
    donation = confirm_donation(donation)
    return donation


# ── Entry point ────────────────────────────────────────────────

async def donate_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/donate [slug] — начало разговора."""
    args = context.args

    if args:
        slug = args[0].lower()
        streamer = await _get_streamer(slug)
        if not streamer:
            await update.message.reply_text(
                f'Стример "{slug}" не найден.\n'
                'Попробуйте снова или /cancel'
            )
            return ASK_STREAMER

        context.user_data['streamer'] = streamer
        return await _ask_amount(update.message, streamer)

    await update.message.reply_text(
        'Введите slug стримера (например: aema):\n\n'
        '/cancel — отмена'
    )
    return ASK_STREAMER


# ── Шаг 1: стример ────────────────────────────────────────────

async def receive_streamer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Пользователь ввёл slug."""
    slug = update.message.text.strip().lower()
    streamer = await _get_streamer(slug)

    if not streamer:
        await update.message.reply_text(
            f'Стример "{slug}" не найден.\n'
            'Попробуйте другой slug или /cancel'
        )
        return ASK_STREAMER

    context.user_data['streamer'] = streamer
    return await _ask_amount(update.message, streamer)


# ── Шаг 2: сумма ──────────────────────────────────────────────

async def _ask_amount(message, streamer):
    """Показать быстрые суммы + Назад."""
    keyboard = [
        [
            InlineKeyboardButton('50', callback_data='amount_50'),
            InlineKeyboardButton('100', callback_data='amount_100'),
            InlineKeyboardButton('500', callback_data='amount_500'),
            InlineKeyboardButton('1000', callback_data='amount_1000'),
        ],
        [InlineKeyboardButton('< Назад', callback_data='back_streamer')],
    ]
    await message.reply_text(
        f'Донат для {streamer.display_name}\n\n'
        f'Введите сумму (мин. {streamer.min_donation_amount} RUB)\n'
        'или выберите:',
        reply_markup=InlineKeyboardMarkup(keyboard),
    )
    return ASK_AMOUNT


async def back_to_streamer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Назад → ввод стримера."""
    query = update.callback_query
    await query.answer()
    context.user_data.pop('streamer', None)
    await query.message.reply_text(
        'Введите slug стримера (например: aema):\n\n'
        '/cancel — отмена'
    )
    return ASK_STREAMER


def _get_tg_name(update: Update) -> str:
    """Имя пользователя из Telegram-аккаунта."""
    user = update.effective_user
    if not user:
        return ''
    return user.full_name or user.first_name or ''


async def receive_amount_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Нажата кнопка быстрой суммы."""
    query = update.callback_query
    await query.answer()

    amount = Decimal(query.data.removeprefix('amount_'))
    streamer = context.user_data['streamer']

    if amount < streamer.min_donation_amount:
        await query.message.reply_text(
            f'Минимум: {streamer.min_donation_amount} RUB.'
        )
        return ASK_AMOUNT

    context.user_data['amount'] = amount
    return await _ask_name(query.message, _get_tg_name(update))


async def receive_amount_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Пользователь ввёл сумму текстом."""
    try:
        amount = Decimal(update.message.text.strip())
    except InvalidOperation:
        await update.message.reply_text('Введите число. Например: 100')
        return ASK_AMOUNT

    if amount <= 0:
        await update.message.reply_text('Сумма должна быть положительной.')
        return ASK_AMOUNT

    streamer = context.user_data['streamer']
    if amount < streamer.min_donation_amount:
        await update.message.reply_text(
            f'Минимум: {streamer.min_donation_amount} RUB.'
        )
        return ASK_AMOUNT

    context.user_data['amount'] = amount
    return await _ask_name(update.message, _get_tg_name(update))


# ── Шаг 3: имя ────────────────────────────────────────────────

async def _ask_name(message, tg_name=None):
    """Спросить имя + кнопка TG-имени + Назад."""
    buttons_row = []
    if tg_name:
        buttons_row.append(
            InlineKeyboardButton(tg_name, callback_data='name_tg'),
        )
    buttons_row.append(
        InlineKeyboardButton('Аноним', callback_data='name_skip'),
    )
    keyboard = [
        buttons_row,
        [InlineKeyboardButton('< Назад', callback_data='back_amount')],
    ]
    await message.reply_text(
        'Введите ваше имя:',
        reply_markup=InlineKeyboardMarkup(keyboard),
    )
    return ASK_NAME


async def back_to_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Назад → выбор суммы."""
    query = update.callback_query
    await query.answer()
    context.user_data.pop('amount', None)
    streamer = context.user_data['streamer']
    return await _ask_amount(query.message, streamer)


async def receive_name_tg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Нажата кнопка с TG-именем."""
    query = update.callback_query
    await query.answer()
    context.user_data['donor_name'] = _get_tg_name(update) or 'Аноним'
    return await _ask_message(query.message)


async def receive_name_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Нажата кнопка 'Аноним'."""
    query = update.callback_query
    await query.answer()
    context.user_data['donor_name'] = 'Аноним'
    return await _ask_message(query.message)


async def receive_name_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Пользователь ввёл имя."""
    name = update.message.text.strip()[:100]
    context.user_data['donor_name'] = name or 'Аноним'
    return await _ask_message(update.message)


# ── Шаг 4: сообщение ──────────────────────────────────────────

async def _ask_message(message):
    """Спросить сообщение + Назад."""
    keyboard = [
        [InlineKeyboardButton('Пропустить', callback_data='msg_skip')],
        [InlineKeyboardButton('< Назад', callback_data='back_name')],
    ]
    await message.reply_text(
        'Сообщение для стримера:',
        reply_markup=InlineKeyboardMarkup(keyboard),
    )
    return ASK_MESSAGE


async def back_to_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Назад → ввод имени."""
    query = update.callback_query
    await query.answer()
    context.user_data.pop('donor_name', None)
    return await _ask_name(query.message, _get_tg_name(update))


async def receive_message_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Нажата кнопка 'Пропустить'."""
    query = update.callback_query
    await query.answer()
    context.user_data['message'] = ''
    return await _show_confirm(query.message, context)


async def receive_message_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Пользователь ввёл сообщение."""
    context.user_data['message'] = update.message.text.strip()[:500]
    return await _show_confirm(update.message, context)


# ── Шаг 5: подтверждение ──────────────────────────────────────

async def _show_confirm(message, context):
    """Итог + Отправить / Изменить / Отмена."""
    data = context.user_data
    text = (
        'Подтвердите донат:\n\n'
        f'Стример: {data["streamer"].display_name}\n'
        f'Сумма: {data["amount"]} RUB\n'
        f'Имя: {data["donor_name"]}\n'
        f'Сообщение: {data.get("message") or "—"}\n\n'
        'Всё верно?'
    )
    keyboard = [
        [InlineKeyboardButton('Отправить', callback_data='confirm_yes')],
        [
            InlineKeyboardButton('< Изменить', callback_data='back_message'),
            InlineKeyboardButton('Отмена', callback_data='confirm_no'),
        ],
    ]
    await message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard))
    return CONFIRM


async def back_to_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Назад → ввод сообщения."""
    query = update.callback_query
    await query.answer()
    context.user_data.pop('message', None)
    return await _ask_message(query.message)


async def confirm_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Подтверждение → выбор оплаты."""
    query = update.callback_query
    await query.answer()

    if query.data == 'confirm_no':
        await query.message.reply_text('Донат отменён.')
        context.user_data.clear()
        return ConversationHandler.END

    return await _show_payment_choice(query.message)


# ── Шаг 6: выбор способа оплаты ───────────────────────────────

async def _show_payment_choice(message):
    """Кнопки оплаты + Назад."""
    keyboard = [
        [InlineKeyboardButton('Telegram Stars', callback_data='pay_stars')],
        [InlineKeyboardButton('Карта / СБП', callback_data='pay_card')],
        [
            InlineKeyboardButton('< Назад', callback_data='back_confirm'),
            InlineKeyboardButton('Отмена', callback_data='pay_cancel'),
        ],
    ]
    await message.reply_text(
        'Выберите способ оплаты:',
        reply_markup=InlineKeyboardMarkup(keyboard),
    )
    return CHOOSE_PAYMENT


async def back_to_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Назад → экран подтверждения."""
    query = update.callback_query
    await query.answer()
    return await _show_confirm(query.message, context)


async def choose_stars(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Оплата Telegram Stars."""
    query = update.callback_query
    await query.answer()

    data = context.user_data

    try:
        donation = await _create_pending_donation(
            streamer=data['streamer'],
            amount=data['amount'],
            donor_name=data['donor_name'],
            message=data.get('message', ''),
        )

        # 1 RUB ≈ 1 Star (курс условный)
        stars_amount = max(1, int(data['amount']))

        await context.bot.send_invoice(
            chat_id=update.effective_chat.id,
            title=f'Донат для {data["streamer"].display_name}',
            description=f'От {data["donor_name"]}: {data.get("message") or "без сообщения"}',
            payload=f'stars_{donation.id}',
            provider_token='',
            currency='XTR',
            prices=[LabeledPrice(label='Донат', amount=stars_amount)],
        )

        await query.message.reply_text(
            'Оплатите через форму выше.',
        )
    except Exception as e:
        logger.error(f'Stars invoice failed: {e}')
        await query.message.reply_text(
            'Ошибка при создании платежа.\nПопробуйте позже.'
        )

    context.user_data.clear()
    return ConversationHandler.END


async def choose_card(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Оплата картой / СБП."""
    query = update.callback_query
    await query.answer()

    data = context.user_data
    from django.conf import settings as django_settings

    try:
        if django_settings.PAYMENT_GATEWAY == 'mock':
            donation = await _create_and_confirm_donation(
                streamer=data['streamer'],
                amount=data['amount'],
                donor_name=data['donor_name'],
                message=data.get('message', ''),
            )
            await query.message.reply_text(
                f'Донат отправлен!\n\n'
                f'{data["donor_name"]} -> {data["streamer"].display_name}\n'
                f'Сумма: {donation.amount} {donation.currency}\n\n'
                f'Спасибо за поддержку!',
                reply_markup=_after_donate_keyboard(data['streamer'].slug),
            )
        else:
            donation = await _create_pending_donation(
                streamer=data['streamer'],
                amount=data['amount'],
                donor_name=data['donor_name'],
                message=data.get('message', ''),
            )
            keyboard = [[
                InlineKeyboardButton('Оплатить', url=donation.payment_url),
            ]]
            await query.message.reply_text(
                'Нажмите кнопку для перехода к оплате:',
                reply_markup=InlineKeyboardMarkup(keyboard),
            )
    except Exception as e:
        logger.error(f'Card payment failed: {e}')
        await query.message.reply_text(
            'Ошибка при создании платежа.\nПопробуйте позже.'
        )

    context.user_data.clear()
    return ConversationHandler.END


async def choose_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Отмена на экране выбора оплаты."""
    query = update.callback_query
    await query.answer()
    await query.message.reply_text('Донат отменён.')
    context.user_data.clear()
    return ConversationHandler.END


# ── Отмена ─────────────────────────────────────────────────────

async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/cancel — отмена на любом шаге."""
    await update.message.reply_text('Донат отменён.')
    context.user_data.clear()
    return ConversationHandler.END


# ── Фабрика ───────────────────────────────────────────────────

def build_donate_conversation() -> ConversationHandler:
    """Собрать ConversationHandler для /donate."""
    return ConversationHandler(
        entry_points=[
            CommandHandler('donate', donate_command),
        ],
        per_message=False,
        states={
            ASK_STREAMER: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_streamer),
            ],
            ASK_AMOUNT: [
                CallbackQueryHandler(back_to_streamer, pattern=r'^back_streamer$'),
                CallbackQueryHandler(receive_amount_button, pattern=r'^amount_'),
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_amount_text),
            ],
            ASK_NAME: [
                CallbackQueryHandler(back_to_amount, pattern=r'^back_amount$'),
                CallbackQueryHandler(receive_name_tg, pattern=r'^name_tg$'),
                CallbackQueryHandler(receive_name_button, pattern=r'^name_skip$'),
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_name_text),
            ],
            ASK_MESSAGE: [
                CallbackQueryHandler(back_to_name, pattern=r'^back_name$'),
                CallbackQueryHandler(receive_message_button, pattern=r'^msg_skip$'),
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_message_text),
            ],
            CONFIRM: [
                CallbackQueryHandler(back_to_message, pattern=r'^back_message$'),
                CallbackQueryHandler(confirm_handler, pattern=r'^confirm_'),
            ],
            CHOOSE_PAYMENT: [
                CallbackQueryHandler(back_to_confirm, pattern=r'^back_confirm$'),
                CallbackQueryHandler(choose_stars, pattern=r'^pay_stars$'),
                CallbackQueryHandler(choose_card, pattern=r'^pay_card$'),
                CallbackQueryHandler(choose_cancel, pattern=r'^pay_cancel$'),
            ],
        },
        fallbacks=[
            CommandHandler('cancel', cancel_command),
        ],
    )
