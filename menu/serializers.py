from rest_framework import serializers

from cafes.models import LEGACY_CAFE_ID

from .models import Category, MenuItem, Table


class CategorySerializer(serializers.ModelSerializer):
    items_count = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = ['id', 'name', 'p_name', 'slug', 'description', 'icon', 'is_active', 'order', 'items_count']

    def validate_slug(self, value):
        categories = Category.objects.filter(cafe_id=self.context.get('cafe_id', LEGACY_CAFE_ID), slug=value)
        if self.instance:
            categories = categories.exclude(pk=self.instance.pk)
        if categories.exists():
            raise serializers.ValidationError('This slug is already used in this café.')
        return value

    def get_items_count(self, obj) -> int:
        if hasattr(obj, 'items_count'):
            return obj.items_count
        return obj.items.filter(is_active=True, is_available=True).count()


class MenuItemSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)

    class Meta:
        model = MenuItem
        fields = ['id', 'name', 'p_name', 'description', 'p_description',
                'ingredients', 'p_ingredients', 'price', 'image',
                'category', 'category_name', 'is_available', 'is_active', 'is_popular']

    def get_fields(self):
        fields = super().get_fields()
        fields['category'].queryset = Category.objects.filter(
            cafe_id=self.context.get('cafe_id', LEGACY_CAFE_ID),
        )
        return fields


class MenuItemDetailSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)

    class Meta:
        model = MenuItem
        fields = ['id', 'name', 'p_name', 'description', 'p_description',
                  'ingredients', 'p_ingredients', 'price', 'image',
                  'category', 'category_name', 'is_available', 'is_active',
                  'is_popular', 'created_at', 'updated_at']

class TableSerializer(serializers.ModelSerializer):
    is_active = serializers.BooleanField(default=True)

    class Meta:
        model = Table
        fields = ['id', 'table_number', 'qr_code', 'capacity', 'location', 'is_active']

    def get_fields(self):
        fields = super().get_fields()
        view = self.context.get('view')
        if view and 'cafe_slug' in view.kwargs:
            fields['qr_code'] = serializers.CharField(read_only=True)
        return fields

    def validate_table_number(self, number):
        view = self.context.get('view')
        tables = Table.objects.filter(cafe_id=view.cafe_id if view else LEGACY_CAFE_ID, table_number=number)
        if self.instance:
            tables = tables.exclude(pk=self.instance.pk)
        if tables.exists():
            raise serializers.ValidationError('This table number is already used in this café.')
        return number
