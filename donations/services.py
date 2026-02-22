from django.utils import timezone

from .payment_gateways import get_payment_gateway


def create_payment_for_donation(donation, return_url=''):
    """
    Создать платёж в платёжной системе.

    1. Получаем шлюз (mock или yookassa) через фабрику
    2. Создаём платёж (получаем payment_id и payment_url)
    3. Сохраняем в модель

    Args:
        donation: Donation (status=PENDING)
        return_url: URL возврата после оплаты
    """
    gateway = get_payment_gateway()

    result = gateway.create_payment(
        amount=donation.amount,
        currency=donation.currency,
        description=f'Донат для {donation.streamer.display_name} от {donation.donor_name}',
        idempotency_key=str(donation.idempotency_key),
        return_url=return_url,
    )

    donation.payment_id = result.payment_id
    donation.payment_url = result.payment_url
    donation.save(update_fields=['payment_id', 'payment_url'])

    return donation


def confirm_donation(donation):
    """
    Mock-подтверждение оплаты.

    В реальном проекте здесь была бы проверка статуса платежа
    через API платёжной системы (Stripe, YooKassa и т.д.).
    Сейчас просто меняем статус на COMPLETED.
    """
    if donation.status != 'PENDING':
        raise ValueError('Донат уже обработан')

    donation.status = 'COMPLETED'
    donation.completed_at = timezone.now()
    donation.save(update_fields=['status', 'completed_at'])

    # Отправляем уведомления в фоне через Celery
    from donations.tasks import send_donation_notification
    send_donation_notification.delay(str(donation.id))

    return donation
