from django import forms
from django.contrib import admin, messages
from django.forms.models import BaseInlineFormSet
from rest_framework.exceptions import NotFound, ValidationError

from cafes.admin import LegacyCafeAdmin
from cafes.models import LEGACY_CAFE_ID
from menu.models import MenuItem, Table
from users.models import GuestCustomer

from .models import Order, OrderItem, Payment
from .services import change_order_status, prepare_order_items


class OrderAdminForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = "__all__"

    def clean(self):
        data = super().clean()
        if bool(data.get("user")) == bool(data.get("guest_customer")) and not self.instance.pk:
            raise forms.ValidationError("برای سفارش دقیقاً یک مشتری انتخاب کنید.")
        if (
            data.get("delivery_method") == "delivery"
            and not data.get("delivery_address", "").strip()
        ):
            self.add_error("delivery_address", "آدرس تحویل الزامی است.")
        return data


class NewOrderItemsFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if self.instance.pk or any(self.errors):
            return
        payload = [
            {
                "menu_item_id": form.cleaned_data["menu_item"].pk,
                "quantity": form.cleaned_data["quantity"],
                "notes": form.cleaned_data.get("notes", ""),
            }
            for form in self.forms
            if form.cleaned_data and not form.cleaned_data.get("DELETE")
        ]
        if (
            not payload
            or len(payload) > 100
            or any(not 1 <= item["quantity"] <= 100 for item in payload)
        ):
            raise forms.ValidationError("سفارش باید ۱ تا ۱۰۰ قلم با تعداد مجاز داشته باشد.")
        try:
            self.priced_items, self.items_total = prepare_order_items(payload)
        except ValidationError as exc:
            raise forms.ValidationError(exc.detail["items"]) from exc


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    formset = NewOrderItemsFormSet
    fields = ("menu_item", "quantity", "price", "notes")
    extra = 1
    max_num = 100

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'menu_item':
            kwargs['queryset'] = MenuItem.objects.filter(category__cafe_id=LEGACY_CAFE_ID)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_readonly_fields(self, request, obj=None):
        return self.fields if obj else ("price",)

    def has_add_permission(self, request, obj=None):
        return obj is None and super().has_add_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Order)
class OrderAdmin(LegacyCafeAdmin):
    form = OrderAdminForm
    list_display = ["id", "table", "status", "payment_status", "total_amount", "created_at"]
    list_filter = ["status", "payment_status", "created_at"]
    search_fields = ["id", "table__table_number"]
    readonly_fields = [
        "status",
        "payment_status",
        "total_amount",
        "discount",
        "discount_code_id",
        "tax",
        "created_at",
        "updated_at",
        "served_at",
    ]
    inlines = [OrderItemInline]
    actions = ["confirm_orders", "prepare_orders", "mark_ready", "serve_orders", "cancel_orders"]
    fieldsets = (
        (
            "معلومات سفارش",
            {
                "fields": ("table", "user", "guest_customer", "status", "created_at", "updated_at"),
            },
        ),
        ("تحویل", {"fields": ("delivery_method", "delivery_address")}),
        ("مبالغ", {"fields": ("total_amount", "discount", "discount_code_id", "tax")}),
        ("پرداخت", {"fields": ("payment_status", "served_at")}),
        ("یادداشت", {"fields": ("notes",)}),
    )

    def get_readonly_fields(self, request, obj=None):
        return [*self.readonly_fields, "user", "guest_customer"] if obj else self.readonly_fields

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'table':
            kwargs['queryset'] = Table.objects.filter(cafe_id=LEGACY_CAFE_ID)
        if db_field.name == 'guest_customer':
            kwargs['queryset'] = GuestCustomer.objects.filter(cafe_id=LEGACY_CAFE_ID)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if not change:
            super().save_model(request, obj, form, change)
        elif form.changed_data:
            obj.save(update_fields=[*form.changed_data, "updated_at"])

    def save_formset(self, request, form, formset, change):
        if not change and isinstance(formset, NewOrderItemsFormSet):
            order = form.instance
            for item in formset.priced_items:
                item.order = order
            formset.new_objects = OrderItem.objects.bulk_create(formset.priced_items)
            formset.changed_objects = []
            formset.deleted_objects = []
            order.total_amount = formset.items_total
            order.save(update_fields=["total_amount", "updated_at"])
        else:
            super().save_formset(request, form, formset, change)

    def _transition(self, request, queryset, new_status):
        for order_id in queryset.values_list("pk", flat=True):
            try:
                change_order_status(order_id, new_status)
            except (NotFound, ValidationError) as exc:
                detail = exc.detail["status"] if isinstance(exc, ValidationError) else exc.detail
                self.message_user(request, f"سفارش {order_id}: {detail}", messages.ERROR)

    @admin.action(description="تأیید سفارش‌ها", permissions=["change"])
    def confirm_orders(self, request, queryset):
        self._transition(request, queryset, "confirmed")

    @admin.action(description="انتقال به در حال تهیه", permissions=["change"])
    def prepare_orders(self, request, queryset):
        self._transition(request, queryset, "preparing")

    @admin.action(description="علامت‌گذاری سفارش آماده", permissions=["change"])
    def mark_ready(self, request, queryset):
        self._transition(request, queryset, "ready")

    @admin.action(description="ثبت تحویل سفارش", permissions=["change"])
    def serve_orders(self, request, queryset):
        self._transition(request, queryset, "served")

    @admin.action(description="لغو سفارش‌ها", permissions=["change"])
    def cancel_orders(self, request, queryset):
        self._transition(request, queryset, "cancelled")


@admin.register(OrderItem)
class OrderItemAdmin(LegacyCafeAdmin):
    cafe_lookup = 'order__cafe_id'
    list_display = ["order", "menu_item", "quantity", "price"]
    list_filter = ["order__created_at"]
    search_fields = ["order__id", "menu_item__name"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Payment)
class PaymentAdmin(LegacyCafeAdmin):
    cafe_lookup = 'order__cafe_id'
    list_display = ["id", "order", "amount", "method", "is_successful", "created_at"]
    list_filter = ["method", "is_successful", "created_at"]
    search_fields = ["order__id", "transaction_id"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
