from django.contrib import admin
from .models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ['user', 'title', 'notification_type', 'channel', 'is_sent', 'is_read', 'created_at']
    list_filter = ['notification_type', 'channel', 'is_sent', 'is_read']
    search_fields = ['user__email', 'title', 'message']
    readonly_fields = ['created_at', 'sent_at']

    actions = ['mark_as_sent', 'mark_as_read']

    def mark_as_sent(self, request, queryset):
        queryset.update(is_sent=True, sent_at=datetime.now())

    mark_as_sent.short_description = "Mark selected as sent"

    def mark_as_read(self, request, queryset):
        queryset.update(is_read=True)

    mark_as_read.short_description = "Mark selected as read"