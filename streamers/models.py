import uuid
from django.db import models
from django.contrib.auth.models import User
from django.utils.text import slugify


class StreamerProfile(models.Model):
    """
    Профиль стримера — расширение стандартного User.
    Каждый зарегистрированный пользователь = стример.
    """

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        verbose_name='Пользователь',
        related_name='streamer_profile',
    )
    display_name = models.CharField(
        'Имя на странице доната',
        max_length=100,
    )
    slug = models.SlugField(
        'Уникальный идентификатор ссылки',
        unique=True,
        max_length=50,
        help_text='Используется в URL: /donate/<slug>/',
    )
    donation_page_token = models.UUIDField(
        'Токен страницы',
        default=uuid.uuid4,
        unique=True,
        editable=False,
    )
    telegram_chat_id = models.BigIntegerField(
        'Telegram Chat ID',
        null=True,
        blank=True,
        help_text='Для отправки уведомлений в Telegram',
    )
    telegram_linking_token = models.UUIDField(
        'Токен привязки Telegram',
        null=True,
        blank=True,
        unique=True,
        help_text='Временный токен для deep link привязки',
    )
    min_donation_amount = models.DecimalField(
        'Минимальная сумма доната',
        max_digits=10,
        decimal_places=2,
        default=10.00,
    )
    is_active = models.BooleanField(
        'Активен',
        default=True,
        help_text='Принимает ли стример донаты',
    )
    created_at = models.DateTimeField('Создан', auto_now_add=True)

    class Meta:
        verbose_name = 'Профиль стримера'
        verbose_name_plural = 'Профили стримеров'

    def __str__(self):
        return self.display_name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.user.username)
        super().save(*args, **kwargs)
