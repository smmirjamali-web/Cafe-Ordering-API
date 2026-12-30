from django.db import IntegrityError
from drf_spectacular.utils import PolymorphicProxySerializer, extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from cafes.access import CafeContext, CanManageCafe, CanOperateCafe
from discounts.serializers import DiscountCodeInputSerializer
from users.permissions import IsOrderOwnerOrStaff

from .models import Order, Payment
from .serializers import (
    CreateOrderSerializer,
    GuestOrderDetailSerializer,
    OrderDetailSerializer,
    OrderSerializer,
    OrderStatusSerializer,
    PaymentSerializer,
    TableOrdersSerializer,
)
from .services import ACTIVE_STATUSES, apply_order_discount, change_order_status, create_order


@extend_schema(tags=["Orders"])
class OrderViewSet(CafeContext, viewsets.ModelViewSet):
    queryset = (
        Order.objects.select_related("user", "guest_customer", "table")
        .prefetch_related("items__menu_item")
        .order_by("-created_at", "-pk")
    )
    serializer_class = OrderSerializer

    def get_serializer_class(self):
        if self.action == "retrieve":
            return OrderDetailSerializer
        if self.action == "create":
            return CreateOrderSerializer
        return OrderSerializer

    def get_queryset(self):
        queryset = super().get_queryset().filter(cafe_id=self.cafe_id)
        user = self.request.user
        if self.can_operate_cafe:
            return queryset
        if user.is_authenticated:
            return queryset.filter(user=user)
        return queryset.none()

    def get_permissions(self):
        if self.action == "create":
            return [AllowAny()]
        if self.action in {"update_status", "table_orders"}:
            return [CanOperateCafe()]
        if self.action in {"update", "partial_update", "destroy"}:
            return [CanManageCafe()]
        return [IsAuthenticated(), IsOrderOwnerOrStaff()]

    def _order_detail(self, order_id):
        order = self.queryset.get(pk=order_id, cafe_id=self.cafe_id)
        serializer = (
            OrderDetailSerializer
            if self.request.user.is_authenticated
            else GuestOrderDetailSerializer
        )
        return serializer(order, context=self.get_serializer_context()).data

    def _order_list(self, queryset):
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        return Response(self.get_serializer(queryset, many=True).data)

    @extend_schema(
        responses={
            201: PolymorphicProxySerializer(
                component_name="CreatedOrder",
                serializers=[OrderDetailSerializer, GuestOrderDetailSerializer],
                resource_type_field_name=None,
            )
        }
    )
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = create_order(serializer.validated_data, request.user, cafe_id=self.cafe_id)
        return Response(self._order_detail(order.pk), status=status.HTTP_201_CREATED)

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except IntegrityError as exc:
            conflict = APIException("سوابق پرداخت اجازه حذف سفارش را نمی‌دهند.")
            conflict.status_code = status.HTTP_409_CONFLICT
            raise conflict from exc

    @extend_schema(request=DiscountCodeInputSerializer, responses=OrderDetailSerializer)
    @action(detail=True, methods=["post"])
    def apply_discount(self, request, pk=None, **kwargs):
        serializer = DiscountCodeInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = apply_order_discount(
            self.get_object().pk,
            serializer.validated_data["code"],
            actor=request.user,
            cafe_id=self.cafe_id,
        )
        return Response(self._order_detail(order.pk))

    @extend_schema(request=OrderStatusSerializer)
    @action(detail=True, methods=["patch"])
    def update_status(self, request, pk=None, **kwargs):
        serializer = OrderStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        new_status = serializer.validated_data["status"]
        old_status = change_order_status(self.get_object().pk, new_status, cafe_id=self.cafe_id)
        return Response({"old_status": old_status, "new_status": new_status})

    @extend_schema(parameters=[TableOrdersSerializer], responses=OrderSerializer(many=True))
    @action(detail=False, methods=["get"])
    def table_orders(self, request, **kwargs):
        serializer = TableOrdersSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        orders = self.get_queryset().filter(
            table_id=serializer.validated_data["table_id"],
            status__in=ACTIVE_STATUSES,
        )
        return self._order_list(orders)

    @extend_schema(responses=OrderSerializer(many=True))
    @action(detail=False, methods=["get"])
    def my_orders(self, request, **kwargs):
        return self._order_list(self.get_queryset().filter(user=request.user))


@extend_schema(tags=["Management - Payments"])
class PaymentViewSet(CafeContext, viewsets.ReadOnlyModelViewSet):
    queryset = Payment.objects.select_related("order").all()
    serializer_class = PaymentSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = super().get_queryset().filter(order__cafe_id=self.cafe_id)
        if self.can_manage_cafe:
            return queryset
        if self.request.user.is_authenticated:
            return queryset.filter(order__user=self.request.user)
        return queryset.none()
