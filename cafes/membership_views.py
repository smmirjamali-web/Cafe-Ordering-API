from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework import mixins, serializers, viewsets
from rest_framework.exceptions import ValidationError

from users.phone import PhoneField

from .access import CafeContext, CanManageSubscription, save_with_unique_constraint
from .entitlements import enforce_quota
from .models import CafeMembership

STAFF_ROLES = (CafeMembership.Role.EMPLOYEE, CafeMembership.Role.MANAGER)


class StaffMembershipSerializer(serializers.ModelSerializer):
    phone_number = PhoneField(write_only=True)
    member_phone = serializers.CharField(source="user.phone_number", read_only=True)
    role = serializers.ChoiceField(choices=STAFF_ROLES)

    class Meta:
        model = CafeMembership
        fields = ("id", "phone_number", "member_phone", "role")

    def validate_phone_number(self, value):
        if self.instance:
            raise ValidationError("برای تغییر عضو، عضویت دیگری ثبت کنید.")
        return value


class StaffMembershipViewSet(
    CafeContext, mixins.ListModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin,
    mixins.DestroyModelMixin, viewsets.GenericViewSet,
):
    queryset = CafeMembership.objects.none()
    serializer_class = StaffMembershipSerializer
    permission_classes = [CanManageSubscription]
    http_method_names = ("get", "post", "patch", "delete", "head", "options")

    def get_queryset(self):
        return CafeMembership.objects.filter(cafe_id=self.cafe_id, role__in=STAFF_ROLES).select_related("user").order_by("pk")

    @transaction.atomic
    def perform_create(self, serializer):
        user = get_user_model().objects.filter(
            phone_number=serializer.validated_data.pop("phone_number"), is_active=True,
        ).first()
        if user is None:
            raise ValidationError({"phone_number": "حساب کاربری فعال پیدا نشد."})
        enforce_quota(self.cafe_id, "max_staff", self.get_queryset())
        if CafeMembership.objects.filter(cafe_id=self.cafe_id, user=user).exists():
            raise ValidationError({"phone_number": "این کاربر عضو کافه است."})
        save_with_unique_constraint(serializer, "unique_cafe_membership", "phone_number", cafe_id=self.cafe_id, user=user)
