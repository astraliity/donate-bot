"""
Добавляет поля платёжной системы в Donation.

Трёхшаговая миграция для idempotency_key (unique + callable default):
1. Добавить поля payment_id, payment_url, idempotency_key (без unique)
2. Data migration: сгенерировать уникальные UUID для существующих строк
3. Добавить unique constraint на idempotency_key
"""
import uuid
from django.db import migrations, models


def generate_idempotency_keys(apps, schema_editor):
    """Заполнить idempotency_key уникальными UUID для существующих донатов."""
    Donation = apps.get_model('donations', 'Donation')
    for donation in Donation.objects.all():
        donation.idempotency_key = uuid.uuid4()
        donation.save(update_fields=['idempotency_key'])


class Migration(migrations.Migration):

    dependencies = [
        ('donations', '0001_initial'),
    ]

    operations = [
        # 1. Добавляем поля (idempotency_key пока без unique)
        migrations.AddField(
            model_name='donation',
            name='payment_id',
            field=models.CharField(
                blank=True,
                db_index=True,
                help_text='ID из YooKassa или mock-шлюза',
                max_length=255,
                null=True,
                verbose_name='ID платежа в шлюзе',
            ),
        ),
        migrations.AddField(
            model_name='donation',
            name='payment_url',
            field=models.URLField(
                blank=True,
                default='',
                help_text='URL куда перенаправить для оплаты',
                max_length=500,
                verbose_name='Ссылка на оплату',
            ),
        ),
        migrations.AddField(
            model_name='donation',
            name='idempotency_key',
            field=models.UUIDField(
                default=uuid.uuid4,
                editable=False,
                help_text='Предотвращает двойные платежи',
                null=True,
                verbose_name='Ключ идемпотентности',
            ),
        ),
        # 2. Data migration: уникальные UUID для существующих строк
        migrations.RunPython(
            generate_idempotency_keys,
            migrations.RunPython.noop,
        ),
        # 3. Теперь safe добавить unique constraint
        migrations.AlterField(
            model_name='donation',
            name='idempotency_key',
            field=models.UUIDField(
                default=uuid.uuid4,
                editable=False,
                help_text='Предотвращает двойные платежи',
                unique=True,
                verbose_name='Ключ идемпотентности',
            ),
        ),
    ]
