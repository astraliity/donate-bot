from django.contrib import admin

from .models import Donation


@admin.register(Donation)
class DonationAdmin(admin.ModelAdmin):
    list_display = ('donor_name', 'amount', 'currency', 'streamer', 'status', 'created_at')
    list_filter = ('status', 'currency')
    search_fields = ('donor_name', 'message')
    readonly_fields = ('id', 'created_at', 'completed_at')
