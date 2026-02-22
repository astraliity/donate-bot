# Donate Bot

REST API + Telegram Bot для приёма донатов стримерам. Real-time уведомления через WebSocket и Telegram.

## Стек

| Технология | Назначение |
|-----------|-----------|
| Python 3.12 | Язык |
| Django 5.2 | Web-фреймворк |
| Django REST Framework | REST API |
| PostgreSQL 16 | База данных |
| Redis 7 | Брокер Celery + Channel Layer |
| Celery | Фоновые задачи (уведомления) |
| Django Channels | WebSocket (real-time донаты) |
| python-telegram-bot | Telegram Bot API |
| Docker + Nginx | Контейнеризация + reverse proxy |
| Daphne | ASGI сервер (HTTP + WebSocket) |

## Архитектура

```
Донатер                  Стример
   |                        |
   |  POST /api/donations/  |
   |----------------------->|
   |  confirm payment       |
   |----------------------->|
   |                        |
   |    Celery Worker        |
   |    ┌─────────────┐     |
   |    │ Telegram msg │────>| Telegram
   |    │ WebSocket    │────>| OBS Overlay
   |    └─────────────┘     |
```

### Приложения

- **streamers** — профили стримеров, регистрация, JWT
- **donations** — донаты, mock-оплата, история, аналитика, Celery tasks
- **notifications** — WebSocket consumers (Django Channels)
- **bot** — Telegram бот (команды, привязка аккаунта)

### Модели

- **StreamerProfile** — OneToOne к User: slug, telegram_chat_id, min_donation_amount
- **Donation** — UUID PK, FK к StreamerProfile: donor_name, amount (Decimal), message, status

## API Endpoints

### Авторизация (JWT)

| Метод | URL | Описание |
|-------|-----|----------|
| POST | `/api/auth/register/` | Регистрация стримера |
| POST | `/api/auth/token/` | Получение JWT |
| POST | `/api/auth/token/refresh/` | Обновление JWT |

### Профиль стримера

| Метод | URL | Auth | Описание |
|-------|-----|------|----------|
| GET/PATCH | `/api/auth/streamers/me/` | JWT | Профиль |
| POST | `/api/auth/streamers/me/telegram-link/` | JWT | Ссылка привязки Telegram |
| GET | `/api/auth/streamers/<slug>/public/` | — | Публичная инфо |

### Донаты

| Метод | URL | Auth | Описание |
|-------|-----|------|----------|
| POST | `/api/donations/` | — | Создать донат |
| POST | `/api/donations/<uuid>/confirm/` | — | Mock-подтверждение |
| GET | `/api/donations/history/` | JWT | История |
| GET | `/api/donations/stats/` | JWT | Статистика |

### WebSocket

```
ws://host/ws/donations/<slug>/
```

OBS overlay подключается и получает JSON при каждом донате:
```json
{
    "type": "donation",
    "donor_name": "Fan123",
    "amount": "500.00",
    "message": "Крутой стрим!",
    "currency": "RUB"
}
```

### Telegram Bot

| Команда | Описание |
|---------|----------|
| `/start` | Приветствие |
| `/start <token>` | Привязка аккаунта (deep link) |
| `/link` | Ссылка на страницу доната |
| `/stats` | Статистика за сегодня |

### Страницы

| URL | Описание |
|-----|----------|
| `/donate/<slug>/` | Страница доната (для донатеров) |
| `/overlay/<slug>/` | OBS overlay (для стримеров) |

## Запуск

### Docker (рекомендуется)

```bash
# Клонировать
git clone https://github.com/astraliity/donate-bot.git
cd donate-bot

# Настроить
cp .env.example .env
# Отредактировать .env (TELEGRAM_BOT_TOKEN)

# Запустить (5 сервисов: db, redis, web, celery, nginx)
docker compose up --build
```

Приложение: http://localhost
Admin: http://localhost/admin/

### Локально (без Docker)

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver

# В отдельном терминале (нужен Redis):
celery -A config worker -l info

# Telegram бот (нужен TELEGRAM_BOT_TOKEN в .env):
python manage.py run_bot
```

## Docker Compose — сервисы

| Сервис | Образ | Порт | Назначение |
|--------|-------|------|-----------|
| db | postgres:16-alpine | 5432 | База данных |
| redis | redis:7-alpine | 6379 | Брокер + Channel Layer |
| web | python:3.12-slim | 8000 | Django (Daphne ASGI) |
| celery | python:3.12-slim | — | Фоновые задачи |
| nginx | nginx:alpine | 80 | Reverse proxy |

## Тесты

```bash
python manage.py test
```

30 тестов: регистрация, JWT, донаты, подтверждение, история, статистика, Celery tasks, Telegram bot.

## Полный Flow

1. Стример регистрируется → получает JWT + slug
2. Генерирует ссылку привязки Telegram → переходит → бот сохраняет chat_id
3. Открывает OBS overlay: `/overlay/<slug>/`
4. Донатер заходит: `/donate/<slug>/` → вводит сумму + сообщение → подтверждает
5. Celery task → Telegram уведомление + WebSocket push → overlay показывает анимацию
6. Стример смотрит статистику: API `/api/donations/stats/` или `/stats` в боте
