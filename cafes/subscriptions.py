from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from payments.zarinpal_gateway import ZarinpalGateway

from .models import Cafe, SubscriptionCheckout, SubscriptionPlan

SANDBOX_API = "https://sandbox.zarinpal.com/pg/v4"
GATEWAY_LEASE = timedelta(minutes=2)
CheckoutStatus = SubscriptionCheckout.Status


class CheckoutConflict(APIException):
    status_code = 409
    default_detail = "Another subscription checkout is in progress."


class GatewayUnavailable(APIException):
    status_code = 503
    default_detail = "The subscription sandbox is temporarily unavailable."


def sandbox_gateway(merchant_id):
    return ZarinpalGateway(merchant_id=merchant_id, api_url=SANDBOX_API, sandbox=True)


def subscription_callback(cafe):
    origin = settings.SUBSCRIPTION_ZARINPAL_CALLBACK_ORIGIN
    try:
        parts = urlsplit(origin)
        parts.port
    except ValueError as exc:
        raise GatewayUnavailable("Configure the subscription sandbox callback origin.") from exc
    if (
        parts.scheme != "https" or not parts.hostname or parts.username is not None
        or parts.path not in {"", "/"} or parts.query or parts.fragment
    ):
        raise GatewayUnavailable("Configure an HTTPS origin for subscription callbacks.")
    path = reverse("cafes:subscription-callback", kwargs={"cafe_slug": cafe.slug})
    return f"https://{parts.netloc}{path}"


@transaction.atomic
def reserve_checkout(cafe_id, owner, plan_slug, merchant_id):
    now = timezone.now()
    cafe = Cafe.objects.select_for_update().get(pk=cafe_id)
    if not cafe.is_active:
        raise CheckoutConflict("Subscription checkout is suspended for this café.")
    open_checkout = SubscriptionCheckout.objects.filter(
        cafe=cafe, status__in=(CheckoutStatus.INITIATING, CheckoutStatus.PENDING),
    ).first()
    if open_checkout and open_checkout.status == CheckoutStatus.INITIATING:
        if open_checkout.created_at > now - GATEWAY_LEASE:
            raise CheckoutConflict()
        # An initiation with no stored authority never exposed a checkout URL.
        open_checkout.status = CheckoutStatus.FAILED
        open_checkout.save(update_fields=["status"])
        open_checkout = None
    if open_checkout:
        if open_checkout.plan.slug != plan_slug:
            raise CheckoutConflict("Finish the current checkout before selecting another plan.")
        return open_checkout, False
    plan = get_object_or_404(SubscriptionPlan.objects.filter(is_active=True), slug=plan_slug)
    checkout = SubscriptionCheckout.objects.create(
        cafe=cafe, plan=plan, requested_by=owner, plan_name=plan.name, merchant_id=merchant_id,
        price_toman=plan.price_toman, duration_days=plan.duration_days,
        entitlement_snapshot=plan.entitlements(),
    )
    return checkout, True


def initiate_subscription(cafe, owner, plan_slug):
    callback = subscription_callback(cafe)
    merchant_id = settings.SUBSCRIPTION_ZARINPAL_SANDBOX_MERCHANT_ID
    if not merchant_id:
        raise GatewayUnavailable("Configure the subscription sandbox merchant.")
    checkout, created = reserve_checkout(cafe.pk, owner, plan_slug, merchant_id)
    if not created:
        return checkout, False

    result = sandbox_gateway(checkout.merchant_id).request_payment(
        checkout.price_toman, checkout.pk, owner.email, owner.phone_number, callback,
        description=f"اشتراک {checkout.plan_name} - {cafe.name}",
    )
    pending = SubscriptionCheckout.objects.filter(pk=checkout.pk, status=CheckoutStatus.INITIATING)
    authority = result.get("authority")
    if not (result.get("success") and isinstance(authority, str) and 0 < len(authority) <= 200):
        pending.update(status=CheckoutStatus.FAILED)
        if result.get("retryable") or result.get("success"):
            raise GatewayUnavailable()
        raise ValidationError("The sandbox rejected this subscription payment request.")
    try:
        updated = pending.update(status=CheckoutStatus.PENDING, authority=authority)
    except IntegrityError as exc:
        constraint = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", "")
        if constraint != "unique_subscription_authority":
            raise
        pending.update(status=CheckoutStatus.FAILED)
        raise GatewayUnavailable() from exc
    if updated != 1:
        raise CheckoutConflict()
    checkout.refresh_from_db()
    return checkout, True


@transaction.atomic
def claim_verification(cafe_id, authority):
    now = timezone.now()
    checkout = get_object_or_404(
        SubscriptionCheckout.objects.select_for_update(),
        cafe_id=cafe_id, authority=authority,
    )
    if checkout.status == CheckoutStatus.PAID:
        return checkout, None
    if checkout.status not in {CheckoutStatus.PENDING, CheckoutStatus.FAILED}:
        raise ValidationError("This subscription checkout cannot be verified.")
    if checkout.verification_started_at and checkout.verification_started_at > now - GATEWAY_LEASE:
        raise CheckoutConflict("This payment is already being verified.")
    checkout.verification_started_at = now
    checkout.save(update_fields=["verification_started_at"])
    return checkout, now


@transaction.atomic
def finish_verification(checkout, claimed_at, reference):
    cafe = Cafe.objects.select_for_update().get(pk=checkout.cafe_id)
    payment = SubscriptionCheckout.objects.select_for_update().get(pk=checkout.pk, cafe=cafe)
    if payment.status == CheckoutStatus.PAID:
        return payment, True
    if payment.verification_started_at != claimed_at:
        raise CheckoutConflict("Another attempt is verifying this payment.")

    now = timezone.now()
    previous_end = SubscriptionCheckout.objects.filter(cafe=cafe, status=CheckoutStatus.PAID).order_by(
        "-ends_at",
    ).values_list("ends_at", flat=True).first()
    starts_at = max(now, cafe.subscription_expires_at or now, previous_end or now)
    payment.starts_at = starts_at
    payment.ends_at = starts_at + timedelta(days=payment.duration_days)
    payment.paid_at = now
    payment.gateway_reference = reference
    payment.status = CheckoutStatus.PAID
    payment.verification_started_at = None
    payment.save(update_fields=[
        "starts_at", "ends_at", "paid_at", "gateway_reference", "status", "verification_started_at",
    ])
    cafe.subscription_expires_at = payment.ends_at
    cafe.save(update_fields=["subscription_expires_at"])
    return payment, False


def verify_subscription(cafe_id, authority):
    checkout, claimed_at = claim_verification(cafe_id, authority)
    if claimed_at is None:
        return checkout, True
    result = sandbox_gateway(checkout.merchant_id).verify_payment(authority, checkout.price_toman)
    reference = result.get("ref_id")
    if result.get("success") and reference:
        return finish_verification(checkout, claimed_at, str(reference))

    retryable = result.get("retryable") or result.get("success")
    SubscriptionCheckout.objects.filter(pk=checkout.pk, verification_started_at=claimed_at).update(
        verification_started_at=None,
        status=checkout.status if retryable else CheckoutStatus.FAILED,
    )
    if retryable:
        raise GatewayUnavailable()
    raise ValidationError("The sandbox did not confirm this subscription payment.")
