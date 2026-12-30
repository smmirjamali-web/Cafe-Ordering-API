from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from cafes.access import CafeContext, CanManageCafe, save_with_unique_constraint

from .models import DiscountCode, DiscountCodeUsage
from .serializers import (
    DiscountCodeDetailSerializer,
    DiscountCodeSerializer,
    DiscountCodeUsageSerializer,
    ValidateDiscountSerializer,
)


@extend_schema(tags=['Discounts'])
class DiscountCodeViewSet(CafeContext, viewsets.ReadOnlyModelViewSet):
    queryset = DiscountCode.objects.filter(
        is_active=True
    )

    serializer_class = DiscountCodeSerializer

    def get_queryset(self):
        """
        کاربر عمومی فقط برای validate_code
        به یک کد فعال دسترسی دارد.
        Admin می‌تواند همه کدها را ببیند.
        """

        if self.can_manage_cafe:
            return DiscountCode.objects.filter(cafe_id=self.cafe_id).order_by(
                '-created_at'
            )

        return DiscountCode.objects.filter(
            cafe_id=self.cafe_id, is_active=True,
        )

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return DiscountCodeDetailSerializer

        return DiscountCodeSerializer

    def get_permissions(self):
        """
        validate_code عمومی است.
        مشاهده کدهای تخفیف فقط برای Admin.
        """

        if self.action == 'validate_code':
            return [AllowAny()]

        return [CanManageCafe()]

    @extend_schema(request=ValidateDiscountSerializer)
    @action(
        detail=False,
        methods=['post']
    )
    def validate_code(self, request, **kwargs):
        """
        بررسی اولیه معتبر بودن کد تخفیف.
        """

        serializer = ValidateDiscountSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        code_str = serializer.validated_data['code']
        order_amount = serializer.validated_data['order_amount']

        code = (
            DiscountCode.objects
            .filter(cafe_id=self.cafe_id, code=code_str)
            .first()
        )

        if code is None:
            return Response(
                {
                    'valid': False,
                    'error': 'کد تخفیف معتبر نیست.',
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        is_valid, message = code.is_valid()

        if not is_valid:
            return Response(
                {
                    'valid': False,
                    'error': message,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if order_amount < code.min_order_amount:
            return Response(
                {
                    'valid': False,
                    'error': (
                        f'حداقل مبلغ سفارش '
                        f'{code.min_order_amount} '
                        f'تومان است.'
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        discount_amount = code.calculate_discount(
            order_amount
        )

        final_amount = max(
            0,
            order_amount - discount_amount
        )

        return Response(
            {
                'valid': True,
                'code': code.code,
                'discount_type': code.discount_type,
                'discount_value': code.discount_value,
                'discount_amount': discount_amount,
                'final_amount': final_amount,
            },
            status=status.HTTP_200_OK,
        )


class CafeDiscountCodeViewSet(mixins.CreateModelMixin, mixins.UpdateModelMixin, DiscountCodeViewSet):
    def get_serializer_context(self):
        return {**super().get_serializer_context(), 'cafe_id': self.cafe_id}

    def get_serializer_class(self):
        if self.action in {'create', 'update', 'partial_update'}:
            return DiscountCodeDetailSerializer
        return super().get_serializer_class()

    def perform_create(self, serializer):
        save_with_unique_constraint(serializer, 'unique_cafe_discount_code', 'code', cafe_id=self.cafe_id)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action in {'update', 'partial_update'}:
            return queryset.select_for_update()
        return queryset

    def perform_update(self, serializer):
        save_with_unique_constraint(serializer, 'unique_cafe_discount_code', 'code')


@extend_schema(tags=['Management - Discounts'])
class DiscountCodeUsageViewSet(CafeContext, viewsets.ReadOnlyModelViewSet):
    """
    سابقه استفاده از کدهای تخفیف.
    فقط Admin مجاز است.
    """

    queryset = (
        DiscountCodeUsage.objects
        .select_related(
            'discount_code',
            'user',
        )
        .all()
    )

    serializer_class = DiscountCodeUsageSerializer
    permission_classes = [CanManageCafe]

    def get_queryset(self):
        return super().get_queryset().filter(discount_code__cafe_id=self.cafe_id)
