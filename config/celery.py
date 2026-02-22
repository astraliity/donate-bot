"""
Celery — система фоновых задач.

Как это работает:
  1. Код вызывает task.delay(args) → задача отправляется в Redis (брокер)
  2. Celery worker забирает задачу из Redis
  3. Worker выполняет задачу в отдельном процессе
  4. Результат сохраняется в Redis (backend)

Зачем?
  - Не блокировать HTTP-ответ (донатер не ждёт пока Telegram получит уведомление)
  - Ретраи при ошибках (Telegram недоступен → повторить через 5 секунд)
  - Масштабирование (можно запустить 10 workers)
"""
import os
from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

app = Celery('donate_bot')

# Все настройки CELERY_* из settings.py
app.config_from_object('django.conf:settings', namespace='CELERY')

# Автоматически находит tasks.py в каждом приложении
app.autodiscover_tasks()
