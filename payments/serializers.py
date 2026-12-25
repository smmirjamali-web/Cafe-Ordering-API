from collections.abc import Mapping

from rest_framework import serializers

from .models import PaymentGatewayConfig, PaymentTransaction


class PaymentGatewayConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentGatewayConfig
        fields = [
            'id',
            'gateway_name',
            'is_active',
        ]

        read_only_fields = fields


class PaymentTransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentTransaction
        fields = [
            'id',
            'order',
            'gateway',
            'amount',
            'status',
            'reference_id',
            'created_at',
            'verified_at',
        ]

        read_only_fields = fields


class InitiatePaymentSerializer(serializers.Serializer):
    order_id = serializers.IntegerField(
        min_value=1, max_value=2**63 - 1,
    )

    gateway = serializers.ChoiceField(
        choices=[
            'zarinpal',
            'starpay',
        ]
    )

class PaymentCallbackSerializer(serializers.Serializer):
    authority = serializers.CharField(max_length=200)
    status = serializers.ChoiceField(choices=('OK', 'NOK'))

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            data = {
                'authority': data.get('Authority') or data.get('authority'),
                'status': data.get('Status') or data.get('status'),
            }
        return super().to_internal_value(data)
