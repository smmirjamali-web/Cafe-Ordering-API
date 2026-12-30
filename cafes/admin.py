from django import forms
from django.contrib import admin
from django.db import transaction

from .models import (
    LEGACY_CAFE_ID,
    Cafe,
    CafeDomain,
    CafeMembership,
    SubscriptionCheckout,
    SubscriptionPlan,
)


def legacy_unique_form(field):
    class LegacyUniqueForm(forms.ModelForm):
        def clean(self):
            cleaned_data = super().clean()
            value = cleaned_data.get(field)
            if value is not None:
                model = self._meta.model
                duplicate = model._default_manager.filter(cafe_id=LEGACY_CAFE_ID, **{field: value})
                if duplicate.exclude(pk=self.instance.pk).exists():
                    self.add_error(field, 'This value is already used in this café.')
            return cleaned_data

    return LegacyUniqueForm


class LegacyCafeAdmin(admin.ModelAdmin):
    cafe_lookup = 'cafe_id'
    platform_wide = False

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if self.platform_wide and request.user.is_superuser:
            return queryset
        return queryset.filter(**{self.cafe_lookup: LEGACY_CAFE_ID})


class PlatformAdmin(admin.ModelAdmin):
    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


@admin.register(Cafe)
class CafeAdmin(PlatformAdmin):
    list_display = ("name", "slug", "is_active", "subscription_expires_at")
    list_filter = ("is_active",)
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}

    def get_prepopulated_fields(self, request, obj=None):
        return {} if obj else super().get_prepopulated_fields(request, obj)

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.pk == LEGACY_CAFE_ID:
            return ("slug", "is_active", "subscription_expires_at")
        if obj and obj.subscription_checkouts.filter(status=SubscriptionCheckout.Status.PAID).exists():
            return ("slug", "subscription_expires_at")
        return ("slug",) if obj else ()

    @transaction.atomic
    def save_model(self, request, obj, form, change):
        if not change:
            return super().save_model(request, obj, form, change)
        Cafe.objects.select_for_update().get(pk=obj.pk)
        fields = set(form.changed_data) - set(self.get_readonly_fields(request, obj))
        if fields:
            obj.save(update_fields=fields)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CafeMembership)
class CafeMembershipAdmin(PlatformAdmin):
    list_display = ("cafe", "user", "role")
    list_filter = ("role", "cafe")
    autocomplete_fields = ("cafe", "user")


@admin.register(SubscriptionPlan)
class SubscriptionPlanAdmin(PlatformAdmin):
    list_display = ("name", "slug", "price_toman", "duration_days", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "slug")

    def get_readonly_fields(self, request, obj=None):
        return ("slug",) if obj else ()


@admin.register(CafeDomain)
class CafeDomainAdmin(PlatformAdmin):
    list_display = ("hostname", "cafe", "is_active")
    list_filter = ("is_active",)
    search_fields = ("hostname", "cafe__name")
    autocomplete_fields = ("cafe",)


@admin.register(SubscriptionCheckout)
class SubscriptionCheckoutAdmin(PlatformAdmin):
    list_display = ("cafe", "plan_name", "price_toman", "status", "starts_at", "ends_at")
    list_filter = ("status",)
    search_fields = ("cafe__slug", "gateway_reference")
    fields = (
        "id", "cafe", "plan", "requested_by", "plan_name", "price_toman", "duration_days",
        "status", "gateway_reference", "starts_at", "ends_at", "paid_at", "created_at",
    )
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
