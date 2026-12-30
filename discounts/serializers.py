from django.utils import timezone
from rest_framework import serializers

from .models import DiscountCode, DiscountCodeUsage


class DiscountCodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = DiscountCode
        fields = ['id', 'code', 'description', 'discount_type', 'discount_value',
                  'max_discount_amount', 'min_order_amount', 'is_active']


class DiscountCodeDetailSerializer(serializers.ModelSerializer):
    is_active = serializers.BooleanField(default=True)

    class Meta:
        model = DiscountCode
        fields = ['id', 'code', 'description', 'discount_type', 'discount_value',
                  'max_discount_amount', 'min_order_amount', 'max_usage_per_customer',
                  'max_total_usage', 'current_usage', 'is_active', 'valid_from', 'valid_until']
        read_only_fields = ['current_usage']
        extra_kwargs = {'max_usage_per_customer': {'min_value': 0}, 'max_total_usage': {'min_value': 0}}

    def validate(self, attrs):
        def value(field, default=None):
            return attrs.get(field, getattr(self.instance, field, default))

        if value('discount_type', 'percentage') == 'percentage' and value('discount_value', 0) > 100:
            raise serializers.ValidationError({'discount_value': 'Percentage cannot exceed 100.'})
        start, end = value('valid_from', timezone.now()), value('valid_until')
        if start and end and end <= start:
            raise serializers.ValidationError({'valid_until': 'Expiry must follow the start date.'})
        return attrs


class DiscountCodeUsageSerializer(serializers.ModelSerializer):
    class Meta:
        model = DiscountCodeUsage
        fields = ['id', 'discount_code', 'user', 'guest_phone', 'order_id',
                  'discount_amount', 'used_at']

class DiscountCodeInputSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=50)


class ValidateDiscountSerializer(DiscountCodeInputSerializer):
    order_amount = serializers.IntegerField(min_value=0, max_value=9_999_999_999, default=0)
