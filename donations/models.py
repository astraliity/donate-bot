import uuid
from django.db import models


class Donation(models.Model):
    """
    Донат — основная бизнес-сущность.

    UUID вместо auto-increment — безопаснее для финансовых сущностей.
    Decimal вместо Float — точные деньги без ошибок округления.
    """

    STATUS_CHOICES = [
        ('PENDING', 'Ожидает оплаты'),
        ('COMPLETED', 'Оплачен'),
        ('FAILED', 'Ошибка оплаты'),
    ]

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    streamer = models.ForeignKey(
        'streamers.StreamerProfile',
        on_delete=models.CASCADE,
        verbose_name='Стример',
        related_name='donations',
    )
    donor_name = models.CharField(
        'Имя донатера',
        max_length=100,
        default='Аноним',
    )
    amount = models.DecimalField(
        'Сумма',
        max_digits=10,
        decimal_places=2,
    )
    currency = models.CharField(
        'Валюта',
        max_length=3,
        default='RUB',
    )
    message = models.TextField(
        'Сообщение',
        blank=True,
        max_length=500,
    )
    status = models.CharField(
        'Статус',
        max_length=20,
        choices=STATUS_CHOICES,
        default='PENDING',
    )
    # --- Платёжная система ---
    payment_id = models.CharField(
        'ID платежа в шлюзе',
        max_length=255,
        null=True,
        blank=True,
        db_index=True,
        help_text='ID из YooKassa или mock-шлюза',
    )
    payment_url = models.URLField(
        'Ссылка на оплату',
        max_length=500,
        blank=True,
        default='',
        help_text='URL куда перенаправить для оплаты',
    )
    idempotency_key = models.UUIDField(
        'Ключ идемпотентности',
        default=uuid.uuid4,
        unique=True,
        editable=False,
        help_text='Предотвращает двойные платежи',
    )

    # --- Даты ---
    created_at = models.DateTimeField('Создан', auto_now_add=True)
    completed_at = models.DateTimeField('Оплачен', null=True, blank=True)

    class Meta:
        verbose_name = 'Донат'
        verbose_name_plural = 'Донаты'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.donor_name}: {self.amount} {self.currency} → {self.streamer}'
