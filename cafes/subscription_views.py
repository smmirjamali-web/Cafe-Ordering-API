from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import generics, serializers, status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.renderers import JSONRenderer, TemplateHTMLRenderer
from rest_framework.response import Response

from payments.serializers import PaymentCallbackSerializer
from payments.zarinpal_gateway import ZarinpalGateway

from .access import CafeContext, CanManageSubscription
from .entitlements import effective_entitlements
from .models import Cafe, SubscriptionCheckout, SubscriptionPlan
from .subscriptions import initiate_subscription, verify_subscription


class SubscriptionPlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = SubscriptionPlan
        fields = (
            "slug", "name", "price_toman", "duration_days", "max_menu_items", "max_tables",
            "max_staff", "allows_ordering", "allows_online_payments",
        )
        read_only_fields = fields


class SubscriptionCheckoutSerializer(serializers.ModelSerializer):
    plan = serializers.SlugRelatedField(slug_field="slug", read_only=True)
    payment_url = serializers.SerializerMethodField()

    class Meta:
        model = SubscriptionCheckout
        fields = (
            "id", "plan", "plan_name", "price_toman", "duration_days", "status", "payment_url",
            "gateway_reference", "starts_at", "ends_at", "paid_at", "created_at",
        )
        read_only_fields = fields

    def get_payment_url(self, checkout) -> str | None:
        if checkout.status == SubscriptionCheckout.Status.PENDING and checkout.authority:
            return ZarinpalGateway.payment_url(checkout.authority, sandbox=True)
        return None


class SubscriptionStatusSerializer(serializers.Serializer):
    is_active = serializers.BooleanField()
    status = serializers.ChoiceField(choices=("active", "expired", "suspended"))
    expires_at = serializers.DateTimeField(allow_null=True)
    entitlements = serializers.DictField()
    current_plan = SubscriptionCheckoutSerializer(allow_null=True)
    scheduled_plans = SubscriptionCheckoutSerializer(many=True)
    available_plans = SubscriptionPlanSerializer(many=True)


class StartSubscriptionSerializer(serializers.Serializer):
    plan = serializers.SlugField(max_length=80)


class SubscriptionCallbackResultSerializer(serializers.Serializer):
    status = serializers.CharField()
    ref_id = serializers.CharField()
    already_verified = serializers.BooleanField()


class SubscriptionContext(CafeContext):
    permission_classes = [CanManageSubscription]

    def cafe_queryset(self):
        return Cafe.objects.all()


class SubscriptionStatusView(SubscriptionContext, generics.RetrieveAPIView):
    serializer_class = SubscriptionStatusSerializer

    def get_object(self):
        cafe = self.cafe
        now = timezone.now()
        paid = cafe.subscription_checkouts.filter(status=SubscriptionCheckout.Status.PAID).select_related("plan")
        state = cafe.subscription_state(now)
        return {
            "is_active": state == "active",
            "status": state,
            "expires_at": cafe.subscription_expires_at,
            "entitlements": effective_entitlements(cafe.pk, now),
            "current_plan": paid.filter(starts_at__lte=now, ends_at__gt=now).order_by("-starts_at").first(),
            "scheduled_plans": paid.filter(starts_at__gt=now).order_by("starts_at"),
            "available_plans": SubscriptionPlan.objects.filter(is_active=True),
        }


@extend_schema_view(
    post=extend_schema(
        request=StartSubscriptionSerializer,
        responses={200: SubscriptionCheckoutSerializer, 201: SubscriptionCheckoutSerializer},
    ),
)
class SubscriptionCheckoutsView(SubscriptionContext, generics.ListCreateAPIView):
    queryset = SubscriptionCheckout.objects.none()
    serializer_class = SubscriptionCheckoutSerializer

    def get_queryset(self):
        return self.cafe.subscription_checkouts.select_related("plan")

    def get_serializer_class(self):
        if self.request.method == "POST":
            return StartSubscriptionSerializer
        return super().get_serializer_class()

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        checkout, created = initiate_subscription(self.cafe, request.user, serializer.validated_data["plan"])
        return Response(
            SubscriptionCheckoutSerializer(checkout).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class SubscriptionVerifyView(SubscriptionContext, generics.GenericAPIView):
    queryset = SubscriptionCheckout.objects.none()
    serializer_class = SubscriptionCheckoutSerializer
    lookup_url_kwarg = "checkout_id"

    def get_queryset(self):
        return self.cafe.subscription_checkouts.select_related("plan")

    @extend_schema(request=None, responses=SubscriptionCheckoutSerializer)
    def post(self, request, *args, **kwargs):
        checkout = self.get_object()
        if not checkout.authority:
            raise ValidationError("There is no gateway authority for this checkout.")
        verified, _ = verify_subscription(self.cafe_id, checkout.authority)
        return Response(self.get_serializer(verified).data)


@method_decorator(never_cache, name="dispatch")
class SubscriptionCallbackView(SubscriptionContext, generics.GenericAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    renderer_classes = [JSONRenderer, TemplateHTMLRenderer]
    serializer_class = PaymentCallbackSerializer

    @extend_schema(
        parameters=[OpenApiParameter("Authority", str, required=True), OpenApiParameter("Status", str, required=True)],
        responses={200: SubscriptionCallbackResultSerializer, 302: None},
    )
    def get(self, request, *args, **kwargs):
        return self._gateway_return(request, request.query_params)

    @extend_schema(request=PaymentCallbackSerializer, responses={200: SubscriptionCallbackResultSerializer, 302: None})
    def post(self, request, *args, **kwargs):
        return self._gateway_return(request, request.data)

    def _gateway_return(self, request, data):
        if request.accepted_renderer.format != "html":
            return self._verify(data)
        try:
            self._verify(data)
        except (APIException, Http404) as exc:
            if getattr(exc, "status_code", None) in (409, 503):
                messages.warning(request, "تأیید پرداخت در انتظار بررسی است. وضعیت آن را در پنل بررسی کنید.")
            else:
                messages.error(request, "پرداخت اشتراک تأیید نشد. وضعیت یا تلاش مجدد را در پنل بررسی کنید.")
        else:
            messages.success(request, "پرداخت تأیید شد و دورهٔ اشتراک ثبت شد.")
        return redirect("cafe_panel:subscription", cafe_slug=self.kwargs["cafe_slug"])

    def _verify(self, data):
        callback = self.get_serializer(data=data)
        callback.is_valid(raise_exception=True)
        checkout, replay = verify_subscription(self.cafe_id, callback.validated_data["authority"])
        return Response({"status": checkout.status, "ref_id": checkout.gateway_reference, "already_verified": replay})
