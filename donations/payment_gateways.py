"""
Абстракция платёжного шлюза.

Паттерн Strategy: единый интерфейс для mock (dev) и YooKassa (prod).
Переключение через settings.PAYMENT_GATEWAY = 'mock' / 'yookassa'.

Как подключить реальную ЮKassa:
  1. pip install yookassa (или httpx-запросы напрямую)
  2. В .env: PAYMENT_GATEWAY=yookassa, YOOKASSA_SHOP_ID=..., YOOKASSA_SECRET_KEY=...
  3. Раскомментировать код в YooKassaGateway.create_payment()
"""
import abc
import hashlib
import hmac
import logging
import uuid
from dataclasses import dataclass
from decimal import Decimal

logger = logging.getLogger(__name__)


@dataclass
class PaymentResult:
    """Результат создания платежа в шлюзе."""
    payment_id: str   # ID платежа в шлюзе (mock_xxx или UUID от YooKassa)
    payment_url: str  # URL для редиректа пользователя на оплату
    status: str       # 'pending' / 'succeeded' / 'canceled'


class PaymentGateway(abc.ABC):
    """
    Интерфейс платёжного шлюза.

    Любой шлюз (YooKassa, Stripe, mock) реализует эти методы.
    """

    @abc.abstractmethod
    def create_payment(
        self,
        amount: Decimal,
        currency: str,
        description: str,
        idempotency_key: str,
        return_url: str,
    ) -> PaymentResult:
        """Создать платёж. Возвращает ID и URL для оплаты."""
        ...

    @abc.abstractmethod
    def verify_webhook_signature(self, body: bytes, signature: str) -> bool:
        """Проверить HMAC-подпись webhook-уведомления."""
        ...


class MockGateway(PaymentGateway):
    """
    Mock-шлюз для разработки.

    - create_payment() генерирует fake payment_id
    - verify_webhook_signature() всегда True (dev-режим)
    """

    def create_payment(self, amount, currency, description, idempotency_key, return_url):
        payment_id = f'mock_{uuid.uuid4().hex[:16]}'
        payment_url = f'/api/donations/mock-confirm/{payment_id}/'

        logger.info(f'MockGateway: платёж {payment_id} на {amount} {currency}')

        return PaymentResult(
            payment_id=payment_id,
            payment_url=payment_url,
            status='pending',
        )

    def verify_webhook_signature(self, body, signature):
        return True


class YooKassaGateway(PaymentGateway):
    """
    Шлюз YooKassa (продакшн).

    Готов к подключению — нужно:
    1. pip install yookassa (или использовать httpx)
    2. YOOKASSA_SHOP_ID и YOOKASSA_SECRET_KEY в .env
    3. Раскомментировать create_payment()

    API docs: https://yookassa.ru/developers/api
    """

    def __init__(self):
        from django.conf import settings
        self.shop_id = settings.YOOKASSA_SHOP_ID
        self.secret_key = settings.YOOKASSA_SECRET_KEY
        self.webhook_secret = settings.YOOKASSA_WEBHOOK_SECRET

    def create_payment(self, amount, currency, description, idempotency_key, return_url):
        """
        Создать платёж через YooKassa API.

        POST https://api.yookassa.ru/v3/payments
        Auth: Basic (shop_id, secret_key)
        Header: Idempotence-Key
        """
        # TODO: Раскомментировать при подключении реальной ЮKassa
        #
        # import httpx
        # response = httpx.post(
        #     'https://api.yookassa.ru/v3/payments',
        #     auth=(self.shop_id, self.secret_key),
        #     headers={'Idempotence-Key': idempotency_key},
        #     json={
        #         'amount': {'value': str(amount), 'currency': currency},
        #         'confirmation': {
        #             'type': 'redirect',
        #             'return_url': return_url,
        #         },
        #         'description': description,
        #         'capture': True,
        #     },
        #     timeout=10,
        # )
        # response.raise_for_status()
        # data = response.json()
        # return PaymentResult(
        #     payment_id=data['id'],
        #     payment_url=data['confirmation']['confirmation_url'],
        #     status=data['status'],
        # )

        raise NotImplementedError(
            'YooKassaGateway: реальный API не подключён. '
            'Установите PAYMENT_GATEWAY=mock в .env для разработки.'
        )

    def verify_webhook_signature(self, body, signature):
        """
        Проверка HMAC-SHA256 подписи от YooKassa.

        hmac.compare_digest() — timing-safe сравнение (защита от timing attack).
        """
        expected = hmac.new(
            self.webhook_secret.encode(),
            body,
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, signature)


def get_payment_gateway() -> PaymentGateway:
    """
    Фабрика: вернуть нужный шлюз по настройке.

    settings.PAYMENT_GATEWAY = 'mock'     → MockGateway()
    settings.PAYMENT_GATEWAY = 'yookassa' → YooKassaGateway()
    """
    from django.conf import settings
    gateway_name = getattr(settings, 'PAYMENT_GATEWAY', 'mock')

    if gateway_name == 'yookassa':
        return YooKassaGateway()
    return MockGateway()
