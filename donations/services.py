from django.utils import timezone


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
