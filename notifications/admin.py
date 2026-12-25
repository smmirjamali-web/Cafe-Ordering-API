from django.contrib import admin

from .models import Notification, NotificationTemplate, OrderNotificationEvent


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ['notification_type', 'channel', 'is_sent', 'sent_at', 'created_at']
    list_filter = ['notification_type', 'channel', 'is_sent', 'created_at']
    search_fields = ['order__id', 'user__phone_number', 'guest_customer__phone_number']
    readonly_fields = ['created_at', 'sent_at', 'last_attempt_at']


@admin.register(NotificationTemplate)
class NotificationTemplateAdmin(admin.ModelAdmin):
    list_display = ['notification_type']
    search_fields = ['notification_type']
    readonly_fields = ['created_at', 'updated_at']

@admin.register(OrderNotificationEvent)
class OrderNotificationEventAdmin(admin.ModelAdmin):
    list_display = ['id', 'order', 'notification_type', 'status', 'attempts', 'last_error']
    list_filter = ['status', 'notification_type']
    search_fields = ['order__id']
    list_select_related = ['order__table']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
