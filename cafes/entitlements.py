from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied

from .models import Cafe, SubscriptionCheckout

DEFAULT_ENTITLEMENTS = {
    "max_menu_items": None,
    "max_tables": None,
    "max_staff": None,
    "allows_ordering": True,
    "allows_online_payments": True,
}


class PlanLimitReached(APIException):
    status_code = 409
    default_detail = "سقف امکانات پلن فعلی کافه پر شده است."


def effective_entitlements(cafe_id, now=None):
    now = timezone.now() if now is None else now
    snapshot = SubscriptionCheckout.objects.filter(
        cafe_id=cafe_id, status=SubscriptionCheckout.Status.PAID, starts_at__lte=now, ends_at__gt=now,
    ).order_by("-starts_at", "pk").values_list("entitlement_snapshot", flat=True).first()
    return {**DEFAULT_ENTITLEMENTS, **(snapshot or {})}


def require_feature(cafe_id, feature):
    if not effective_entitlements(cafe_id)[feature]:
        raise PermissionDenied("این قابلیت در پلن جاری کافه فعال نیست.")


def enforce_quota(cafe_id, limit_name, resources):
    # Keep the café lock until the caller commits the resource creation.
    cafe = Cafe.objects.select_for_update().get(pk=cafe_id)
    if cafe.subscription_state() != "active":
        raise PermissionDenied("اشتراک این کافه فعال نیست.")
    limit = effective_entitlements(cafe_id)[limit_name]
    if limit is not None and resources.count() >= limit:
        raise PlanLimitReached()
