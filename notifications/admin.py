from django.contrib import admin

from cafes.admin import LegacyCafeAdmin, PlatformAdmin, legacy_unique_form
from cafes.models import LEGACY_CAFE_ID
from orders.models import Order
from users.models import GuestCustomer

from .models import Notification, NotificationTemplate, OrderNotificationEvent


@admin.register(Notification)
class NotificationAdmin(LegacyCafeAdmin):
    cafe_lookup = 'order__cafe_id'
    list_display = ['notification_type', 'channel', 'is_sent', 'sent_at', 'created_at']
    list_filter = ['notification_type', 'channel', 'is_sent', 'created_at']
    search_fields = ['order__id', 'user__phone_number', 'guest_customer__phone_number']
    readonly_fields = ['created_at', 'sent_at', 'last_attempt_at']

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'order':
            kwargs['queryset'] = Order.objects.filter(cafe_id=LEGACY_CAFE_ID)
        if db_field.name == 'guest_customer':
            kwargs['queryset'] = GuestCustomer.objects.filter(cafe_id=LEGACY_CAFE_ID)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(NotificationTemplate)
class NotificationTemplateAdmin(LegacyCafeAdmin, PlatformAdmin):
    form = legacy_unique_form('notification_type')
    list_display = ['notification_type']
    search_fields = ['notification_type']
    readonly_fields = ['created_at', 'updated_at']

@admin.register(OrderNotificationEvent)
class OrderNotificationEventAdmin(LegacyCafeAdmin):
    cafe_lookup = 'order__cafe_id'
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
