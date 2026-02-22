from django.contrib import admin

from .models import StreamerProfile


@admin.register(StreamerProfile)
class StreamerProfileAdmin(admin.ModelAdmin):
    list_display = ('display_name', 'slug', 'user', 'is_active', 'telegram_chat_id')
    list_filter = ('is_active',)
    search_fields = ('display_name', 'slug', 'user__username')
    readonly_fields = ('donation_page_token', 'created_at')
