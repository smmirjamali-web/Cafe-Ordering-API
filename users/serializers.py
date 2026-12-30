from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from cafes.models import LEGACY_CAFE_ID

from .models import CustomUser, GuestCustomer
from .phone import PhoneField


class PhoneSerializer(serializers.Serializer):
    phone_number = PhoneField()


class PhoneVerificationSerializer(PhoneSerializer):
    verification_code = serializers.RegexField(r"^[0-9]{6}\Z", write_only=True)


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)


class CustomUserDetailSerializer(serializers.ModelSerializer):
    def validate(self, attrs):
        if "password" in self.initial_data:
            raise serializers.ValidationError(
                {"password": "از مسیر اختصاصی تغییر رمز استفاده کنید."}  # nosec B105 - validation text
            )
        if "phone_number" in self.initial_data:
            raise serializers.ValidationError(
                {"phone_number": "از مسیر تأیید تغییر شماره استفاده کنید."}
            )
        return attrs

    class Meta:
        model = CustomUser
        fields = [
            "id",
            "first_name",
            "last_name",
            "phone_number",
            "email",
            "total_orders",
            "total_spent",
            "loyalty_points",
            "notify_via_sms",
            "notify_via_email",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "phone_number",
            "total_orders",
            "total_spent",
            "loyalty_points",
            "is_active",
            "created_at",
            "updated_at",
        ]


class RegistrationSerializer(CustomUserDetailSerializer):
    phone_number = PhoneField()
    verification_code = serializers.RegexField(r"^[0-9]{6}\Z", write_only=True)
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)

    class Meta(CustomUserDetailSerializer.Meta):
        fields = [*CustomUserDetailSerializer.Meta.fields, "verification_code", "password"]

    def validate(self, attrs):
        candidate = CustomUser(
            username=attrs["phone_number"],
            phone_number=attrs["phone_number"],
            first_name=attrs.get("first_name", ""),
            last_name=attrs.get("last_name", ""),
            email=attrs.get("email", ""),
        )
        validate_password(attrs["password"], candidate)
        return attrs


class GuestRegistrationSerializer(PhoneSerializer):
    name = serializers.CharField(max_length=100, required=False, default="میهمان")
    email = serializers.EmailField(max_length=254, required=False, allow_blank=True, default="")


class GuestCustomerSerializer(serializers.ModelSerializer):
    class Meta:
        model = GuestCustomer
        fields = ["id", "name", "phone_number", "email", "total_orders", "total_spent"]
        read_only_fields = ["id", "total_orders", "total_spent"]

    def validate_phone_number(self, value):
        guests = GuestCustomer.objects.filter(cafe_id=LEGACY_CAFE_ID, phone_number=value)
        if self.instance:
            guests = guests.exclude(pk=self.instance.pk)
        if guests.exists():
            raise serializers.ValidationError('This phone number is already registered in this café.')
        return value
