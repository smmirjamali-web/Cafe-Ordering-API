from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAdminUser, IsAuthenticated
from rest_framework.response import Response

from cafes.access import save_with_unique_constraint
from cafes.models import LEGACY_CAFE_ID

from .models import CustomUser, GuestCustomer
from .permissions import IsOwnerOrStaff
from .phone import send_phone_challenge, verify_phone_challenge
from .serializers import (
    CustomUserDetailSerializer,
    GuestCustomerSerializer,
    GuestRegistrationSerializer,
    PasswordChangeSerializer,
    PhoneSerializer,
    PhoneVerificationSerializer,
    RegistrationSerializer,
)


@extend_schema(tags=["Users"])
class CustomUserViewSet(viewsets.ModelViewSet):
    queryset = CustomUser.objects.all()
    serializer_class = CustomUserDetailSerializer

    @property
    def throttle_scope(self):
        if getattr(self, "action", None) in {
            "create",
            "check_phone",
            "request_phone_verification",
            "change_password",
            "change_phone",
        }:
            return "auth_sensitive"
        return None

    def get_serializer_class(self):
        if self.action == "create":
            return RegistrationSerializer
        return super().get_serializer_class()

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.request.user.is_staff:
            return queryset
        return queryset.filter(pk=self.request.user.pk)

    def get_permissions(self):
        if self.action in {"create", "check_phone", "request_phone_verification"}:
            return [AllowAny()]
        return [IsAuthenticated(), IsOwnerOrStaff()]

    @extend_schema(responses={201: CustomUserDetailSerializer})
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        phone = data["phone_number"]
        verify_phone_challenge(phone, data.pop("verification_code"))
        if CustomUser.objects.filter(phone_number=phone).exists():
            raise ValidationError({"phone_number": "ثبت‌نام با این شماره امکان‌پذیر نیست."})
        try:
            with transaction.atomic():
                user = CustomUser.objects.create_user(**data)
        except IntegrityError:
            if not CustomUser.objects.filter(phone_number=phone).exists():
                raise
            raise ValidationError({"phone_number": "ثبت‌نام با این شماره امکان‌پذیر نیست."}) from None
        return Response(CustomUserDetailSerializer(user).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["get", "patch"])
    def me(self, request):
        if request.method == "GET":
            return Response(self.get_serializer(request.user).data)
        serializer = self.get_serializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @extend_schema(request=PhoneSerializer, responses={202: None})
    @action(detail=False, methods=["post"])
    def check_phone(self, request):
        serializer = PhoneSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response({"accepted": True}, status=status.HTTP_202_ACCEPTED)

    @extend_schema(request=PhoneSerializer, responses={202: None})
    @action(detail=False, methods=["post"])
    def request_phone_verification(self, request):
        serializer = PhoneSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        owner = request.user.pk if request.user.is_authenticated else "registration"
        send_phone_challenge(serializer.validated_data["phone_number"], owner=owner)
        return Response({"accepted": True}, status=status.HTTP_202_ACCEPTED)

    @extend_schema(request=PhoneVerificationSerializer, responses={204: None})
    @action(detail=False, methods=["post"])
    def change_phone(self, request):
        serializer = PhoneVerificationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        phone = serializer.validated_data["phone_number"]
        verify_phone_challenge(
            phone, serializer.validated_data["verification_code"], owner=request.user.pk
        )
        try:
            with transaction.atomic():
                user = CustomUser.objects.select_for_update().get(pk=request.user.pk)
                user.phone_number = phone
                user.username = phone
                user.save(update_fields=["phone_number", "username", "updated_at"])
        except IntegrityError:
            if (
                not CustomUser.objects.filter(phone_number=phone)
                .exclude(pk=request.user.pk)
                .exists()
            ):
                raise
            raise ValidationError({"phone_number": "تغییر به این شماره امکان‌پذیر نیست."}) from None
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(request=PasswordChangeSerializer, responses={204: None})
    @action(detail=False, methods=["post"])
    def change_password(self, request):
        serializer = PasswordChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            user = CustomUser.objects.select_for_update().get(pk=request.user.pk)
            if not user.check_password(serializer.validated_data["current_password"]):
                raise ValidationError({"current_password": "رمز فعلی معتبر نیست."})  # nosec B105 - validation text
            new_password = serializer.validated_data["new_password"]
            try:
                validate_password(new_password, user)
            except DjangoValidationError as exc:
                raise ValidationError({"new_password": exc.messages}) from exc
            user.set_password(new_password)
            user.save(update_fields=["password", "updated_at"])
        if hasattr(request, "session"):
            update_session_auth_hash(request, user)
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Management - Guests"])
class GuestCustomerViewSet(viewsets.ModelViewSet):
    queryset = GuestCustomer.objects.filter(cafe_id=LEGACY_CAFE_ID)
    serializer_class = GuestCustomerSerializer

    def perform_create(self, serializer):
        save_with_unique_constraint(serializer, 'unique_cafe_guest_phone', 'phone_number', cafe_id=LEGACY_CAFE_ID)

    def perform_update(self, serializer):
        save_with_unique_constraint(serializer, 'unique_cafe_guest_phone', 'phone_number')

    def get_permissions(self):
        if self.action == "create_or_get":
            return [AllowAny()]
        return [IsAdminUser()]

    @extend_schema(request=GuestRegistrationSerializer, responses={201: None})
    @action(detail=False, methods=["post"])
    def create_or_get(self, request):
        serializer = GuestRegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        GuestCustomer.objects.get_or_create(
            cafe_id=LEGACY_CAFE_ID,
            phone_number=data["phone_number"],
            defaults={"name": data["name"], "email": data["email"]},
        )
        return Response({"accepted": True}, status=status.HTTP_201_CREATED)
