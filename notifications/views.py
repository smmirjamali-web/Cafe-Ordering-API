from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response

from cafes.access import CafeContext, CanManageCafe, CanOperateCafe, save_with_unique_constraint
from cafes.models import LEGACY_CAFE_ID

from .models import Notification, NotificationTemplate
from .serializers import (
    NotificationSerializer,
    NotificationTemplateSerializer,
)


@extend_schema(tags=['Notifications'])
class NotificationViewSet(CafeContext, viewsets.ReadOnlyModelViewSet):
    """
    مشاهده اطلاع‌رسانی‌های مربوط به کاربر فعلی.
    مدیر می‌تواند تمام اطلاع‌رسانی‌ها را مشاهده کند.
    """

    queryset = Notification.objects.select_related(
        'user',
        'guest_customer',
        'order',
    ).all()

    serializer_class = NotificationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        """
        کاربران عادی فقط اطلاع‌رسانی‌های خودشان را می‌بینند.
        مدیر به تمام اطلاع‌رسانی‌ها دسترسی دارد.
        """

        queryset = super().get_queryset().filter(order__cafe_id=self.cafe_id)

        if self.can_operate_cafe:
            return queryset

        return queryset.filter(
            user=self.request.user
        )

    def get_permissions(self):
        """
        مشاهده اطلاع‌رسانی‌های عادی نیازمند ورود است.
        صف اطلاع‌رسانی‌های ارسال‌نشده مخصوص مدیر است.
        """

        if self.action == 'unsent':
            return [CanOperateCafe()]

        return [IsAuthenticated()]

    @extend_schema(responses=NotificationSerializer(many=True))
    @action(detail=False, methods=['get'])
    def unsent(self, request, **kwargs):
        """
        دریافت اطلاع‌رسانی‌های ارسال‌نشده.
        فقط مدیر مجاز است.
        """

        notifications = self.get_queryset().filter(
            is_sent=False
        ).order_by('created_at', 'pk')

        page = self.paginate_queryset(notifications)
        if page is not None:
            return self.get_paginated_response(self.get_serializer(page, many=True).data)
        return Response(self.get_serializer(notifications, many=True).data)


@extend_schema(tags=['Management - Notifications'])
class NotificationTemplateViewSet(viewsets.ReadOnlyModelViewSet):
    """
    مشاهده قالب‌های اطلاع‌رسانی.
    دسترسی فقط برای مدیر است.
    """

    queryset = NotificationTemplate.objects.filter(cafe_id=LEGACY_CAFE_ID)
    serializer_class = NotificationTemplateSerializer
    permission_classes = [IsAdminUser]


class CafeNotificationTemplateViewSet(
    CafeContext, mixins.CreateModelMixin, mixins.UpdateModelMixin, mixins.DestroyModelMixin,
    NotificationTemplateViewSet,
):
    permission_classes = [CanManageCafe]

    def get_queryset(self):
        return NotificationTemplate.objects.filter(cafe_id=self.cafe_id).order_by('notification_type')

    def perform_create(self, serializer):
        save_with_unique_constraint(serializer, 'unique_cafe_notification_type', 'notification_type', cafe_id=self.cafe_id)

    def perform_update(self, serializer):
        save_with_unique_constraint(serializer, 'unique_cafe_notification_type', 'notification_type')
