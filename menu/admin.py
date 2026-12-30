from django.contrib import admin

from cafes.admin import LegacyCafeAdmin, legacy_unique_form
from cafes.models import LEGACY_CAFE_ID

from .models import Category, MenuItem, Table


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    form = legacy_unique_form('slug')
    list_display = ['name', 'slug', 'is_active', 'order']
    list_editable = ['is_active', 'order']
    search_fields = ['name']
    prepopulated_fields = {'slug': ('name',)}

    def get_queryset(self, request):
        return super().get_queryset(request).filter(cafe_id=LEGACY_CAFE_ID)


@admin.register(MenuItem)
class MenuItemAdmin(admin.ModelAdmin):
    list_display = ['name', 'category', 'price', 'is_available', 'is_active']
    list_filter = ['is_available', 'is_active']
    search_fields = ['name', 'description']
    readonly_fields = ['created_at', 'updated_at']

    def get_queryset(self, request):
        return super().get_queryset(request).filter(category__cafe_id=LEGACY_CAFE_ID)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'category':
            kwargs['queryset'] = Category.objects.filter(cafe_id=LEGACY_CAFE_ID)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(Table)
class TableAdmin(LegacyCafeAdmin):
    form = legacy_unique_form('table_number')
    list_display = ['table_number', 'capacity', 'location', 'is_active']
    list_editable = ['is_active']
    search_fields = ['table_number', 'location']
    readonly_fields = ['created_at', 'updated_at']
