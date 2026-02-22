"""
Management command для запуска Telegram-бота в режиме polling.

Polling = бот сам опрашивает Telegram каждые N секунд.
Webhook = Telegram сам присылает обновления на наш URL.

Polling — для разработки (не нужен публичный URL).
Webhook — для продакшена (эффективнее, быстрее).

Запуск:
  python manage.py run_bot
"""
from django.core.management.base import BaseCommand
from django.conf import settings
from telegram.ext import (
    Application, CommandHandler, PreCheckoutQueryHandler,
    MessageHandler, CallbackQueryHandler, filters,
)

from bot.handlers import (
    start_command,
    link_command,
    stats_command,
    help_command,
    pre_checkout_handler,
    successful_payment_handler,
    again_handler,
    menu_handler,
)
from bot.donate_conversation import build_donate_conversation


class Command(BaseCommand):
    help = 'Запуск Telegram-бота в режиме polling'

    def handle(self, *args, **options):
        token = settings.TELEGRAM_BOT_TOKEN
        if not token:
            self.stderr.write(
                'TELEGRAM_BOT_TOKEN не задан!\n'
                'Установите переменную в .env файле.'
            )
            return

        self.stdout.write('Запуск бота в режиме polling...')

        application = Application.builder().token(token).build()

        # Регистрация обработчиков (ConversationHandler первым)
        application.add_handler(build_donate_conversation())
        application.add_handler(CommandHandler('start', start_command))
        application.add_handler(CommandHandler('link', link_command))
        application.add_handler(CommandHandler('stats', stats_command))
        application.add_handler(CommandHandler('help', help_command))

        # Telegram Payments (Stars)
        application.add_handler(PreCheckoutQueryHandler(pre_checkout_handler))
        application.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment_handler))

        # Кнопки после доната
        application.add_handler(CallbackQueryHandler(again_handler, pattern=r'^again_'))
        application.add_handler(CallbackQueryHandler(menu_handler, pattern=r'^menu$'))

        self.stdout.write(self.style.SUCCESS('Бот запущен! Ctrl+C для остановки.'))
        application.run_polling()
