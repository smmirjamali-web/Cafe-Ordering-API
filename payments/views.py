from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from cafes.access import CafeContext
from cafes.entitlements import effective_entitlements
from cafes.models import Cafe
from orders.models import Order

from .models import PaymentGatewayConfig, PaymentTransaction
from .serializers import (
    InitiatePaymentSerializer,
    PaymentCallbackSerializer,
    PaymentGatewayConfigSerializer,
    PaymentTransactionSerializer,
)
from .services import initiate_payment, verify_payment


def payment_response(result):
    if result['success']:
        return Response(result)
    if result.get('error_code') == 'conflict':
        return Response(result, status=status.HTTP_409_CONFLICT)
    if result.get('error_code') == 'forbidden':
        return Response(result, status=status.HTTP_403_FORBIDDEN)
    if result.get('retryable'):
        return Response(result, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    return Response(result, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(tags=['Payment Methods'])
class PaymentGatewayConfigViewSet(CafeContext, viewsets.ReadOnlyModelViewSet):
    """
    نمایش درگاه‌های پرداخت فعال.

    اطلاعات محرمانه درگاه در Serializer نمایش داده نمی‌شود.
    """

    queryset = PaymentGatewayConfig.objects.filter(
        is_active=True
    )

    serializer_class = PaymentGatewayConfigSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        gateways = super().get_queryset().filter(cafe_id=self.cafe_id)
        if not effective_entitlements(self.cafe_id)['allows_online_payments']:
            return gateways.none()
        return gateways


@extend_schema(tags=['Payments'])
class PaymentTransactionViewSet(CafeContext, viewsets.ReadOnlyModelViewSet):
    """
    مشاهده تراکنش‌های کاربر و مدیریت فرایند پرداخت.
    """

    queryset = (
        PaymentTransaction.objects
        .select_related(
            'order',
            'order__user',
            'order__guest_customer',
        )
        .all()
    )

    serializer_class = PaymentTransactionSerializer

    def cafe_queryset(self):
        if self.action == 'callback':
            return Cafe.objects.all()
        return super().cafe_queryset()

    def get_permissions(self):
        """
        Callback باید بدون JWT قابل دسترسی باشد؛
        سایر عملیات نیازمند ورود هستند.
        """

        if self.action == 'callback':
            return [AllowAny()]

        return [IsAuthenticated()]

    def get_queryset(self):
        """
        مدیر همه تراکنش‌ها را می‌بیند.
        کاربر عادی فقط تراکنش‌های سفارش‌های خودش را می‌بیند.
        """

        queryset = super().get_queryset().filter(order__cafe_id=self.cafe_id)

        if not self.request.user.is_authenticated:
            return queryset.none()

        if self.can_manage_cafe:
            return queryset

        return queryset.filter(
            order__user=self.request.user
        )

    @action(
        detail=False,
        methods=['post'],
    )
    def initiate(self, request, **kwargs):
        """
        شروع پرداخت سفارش متعلق به کاربر واردشده.
        """

        serializer = InitiatePaymentSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data

        # کاربر عادی فقط برای سفارش خودش پرداخت را شروع می‌کند.
        order_queryset = Order.objects.filter(cafe_id=self.cafe_id)
        if not self.can_manage_cafe:
            order_queryset = order_queryset.filter(user=request.user)

        order = order_queryset.select_related('user', 'guest_customer').filter(
            id=data['order_id']
        ).first()

        if order is None:
            return Response(
                {
                    'success': False,
                    'error': 'سفارش یافت نشد یا اجازه دسترسی به آن را ندارید.',
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        if order.payment_status != 'unpaid' or order.status == 'cancelled':
            return payment_response({
                'success': False,
                'error_code': 'conflict',
                'error': 'وضعیت سفارش اجازه شروع پرداخت را نمی‌دهد.',
            })

        # اطلاعات مشتری از سفارش ذخیره‌شده خوانده می‌شود.
        customer_phone = order.get_customer_phone() or ''

        if order.user:
            customer_email = order.user.email or ''
        elif order.guest_customer:
            customer_email = order.guest_customer.email or ''
        else:
            customer_email = ''

        # آدرس Callback از تنظیمات سرور گرفته می‌شود،
        # نه از URL دلخواهی که کلاینت ارسال کرده است.
        result = initiate_payment(
            order_id=order.id,
            gateway_name=data['gateway'],
            customer_email=customer_email,
            customer_phone=customer_phone,
            cafe_id=self.cafe_id,
        )

        return payment_response(result)

    @action(
        detail=False,
        methods=['get', 'post'],
    )
    def callback(self, request, **kwargs):
        """
        دریافت نتیجه بازگشت از درگاه پرداخت.

        پس از دریافت Authority، نتیجه پرداخت مستقیماً
        با درگاه بررسی می‌شود.
        """

        callback_data = request.query_params if request.method == 'GET' else request.data
        serializer = PaymentCallbackSerializer(data=callback_data)
        serializer.is_valid(raise_exception=True)
        scope = {'cafe_id': self.cafe_id} if 'cafe_slug' in self.kwargs else {}
        return payment_response(verify_payment(serializer.validated_data['authority'], **scope))
