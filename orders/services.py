from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from cafes.entitlements import require_feature
from cafes.models import LEGACY_CAFE_ID, CafeMembership
from discounts.models import DiscountCode, DiscountCodeUsage
from menu.models import MenuItem, Table
from notifications.models import OrderNotificationEvent
from users.models import GuestCustomer

from .models import Order, OrderItem

MAX_ORDER_AMOUNT = Decimal("9999999999")
ACTIVE_STATUSES = ("pending", "confirmed", "preparing", "ready")
STATUS_TRANSITIONS = {
    "pending": {"confirmed", "cancelled"},
    "confirmed": {"preparing", "cancelled"},
    "preparing": {"ready", "cancelled"},
    "ready": {"served", "cancelled"},
    "served": set(),
    "cancelled": set(),
}
STATUS_NOTIFICATIONS = {
    "confirmed": "order_confirmed",
    "preparing": "order_preparing",
    "ready": "order_ready",
    "served": "order_served",
    "cancelled": "order_cancelled",
}


def prepare_order_items(item_data, *, cafe_id=LEGACY_CAFE_ID):
    item_ids = {item["menu_item_id"] for item in item_data}
    menu_items = MenuItem.objects.filter(
        is_active=True,
        is_available=True,
        category__is_active=True,
        category__cafe_id=cafe_id,
    ).in_bulk(item_ids)
    missing = sorted(item_ids - menu_items.keys())
    if missing:
        raise ValidationError({"items": f"اقلام در دسترس نیستند: {missing}"})

    items = [
        OrderItem(
            menu_item=menu_items[item["menu_item_id"]],
            quantity=item["quantity"],
            price=menu_items[item["menu_item_id"]].price,
            notes=item.get("notes", ""),
        )
        for item in item_data
    ]
    total = sum((item.get_total() for item in items), Decimal(0))
    if not 0 <= total <= MAX_ORDER_AMOUNT:
        raise ValidationError({"items": "مبلغ کل سفارش خارج از محدوده است."})
    return items, total


@transaction.atomic
def create_order(data, user, *, cafe_id=LEGACY_CAFE_ID):
    require_feature(cafe_id, "allows_ordering")
    items, total = prepare_order_items(data["items"], cafe_id=cafe_id)

    table = None
    if data.get("table_id") is not None:
        table = Table.objects.filter(pk=data["table_id"], cafe_id=cafe_id, is_active=True).first()
        if table is None:
            raise ValidationError({"table_id": "میز وجود ندارد یا غیرفعال است."})

    guest = None
    if not user.is_authenticated:
        guest, _ = GuestCustomer.objects.get_or_create(
            cafe_id=cafe_id,
            phone_number=data["guest_phone"],
            defaults={"name": data.get("guest_name") or "میهمان"},
        )

    order = Order.objects.create(
        cafe_id=cafe_id,
        table=table,
        user=user if user.is_authenticated else None,
        guest_customer=guest,
        delivery_method=data["delivery_method"],
        delivery_address=data.get("delivery_address", ""),
        notes=data.get("notes", ""),
        total_amount=total,
    )
    for item in items:
        item.order = order
    OrderItem.objects.bulk_create(items)
    return order


@transaction.atomic
def apply_order_discount(order_id, code, *, actor=None, cafe_id=LEGACY_CAFE_ID):
    order = Order.objects.select_for_update().filter(pk=order_id, cafe_id=cafe_id).first()
    if order is None:
        raise NotFound()
    if actor is not None and order.user_id != actor.pk:
        can_manage = (
            actor.is_superuser
            or (cafe_id == LEGACY_CAFE_ID and actor.is_staff)
            or CafeMembership.objects.filter(
                cafe_id=cafe_id, user=actor, role__in=(CafeMembership.Role.OWNER, CafeMembership.Role.MANAGER),
            ).exists()
        )
        if not can_manage:
            raise NotFound()
    if order.payment_status != "unpaid" or order.status == "cancelled":
        raise ValidationError({"code": "وضعیت سفارش اجازه اعمال تخفیف نمی‌دهد."})
    if order.payment_transactions.filter(status="pending").exists():
        raise ValidationError({"code": "ابتدا پرداخت معلق را تعیین تکلیف کنید."})
    if (
        order.discount_code_id is not None
        or DiscountCodeUsage.objects.filter(
            order_id=order.pk,
        ).exists()
    ):
        raise ValidationError({"code": "برای این سفارش قبلاً تخفیف ثبت شده است."})

    discount = DiscountCode.objects.select_for_update().filter(cafe_id=cafe_id, code=code).first()
    if discount is None:
        raise ValidationError({"code": "کد تخفیف معتبر نیست."})
    valid, message = discount.is_valid()
    if not valid:
        raise ValidationError({"code": message})

    items_total = sum((item.get_total() for item in order.items.all()), Decimal(0))
    if items_total < discount.min_order_amount:
        raise ValidationError({"code": f"حداقل مبلغ سفارش {discount.min_order_amount} تومان است."})

    guest_phone = order.get_customer_phone() if order.guest_customer_id else ""
    if not order.user_id and not guest_phone:
        raise ValidationError({"code": "مشتری سفارش مشخص نیست."})
    usages = DiscountCodeUsage.objects.filter(discount_code=discount)
    if order.user_id:
        usages = usages.filter(user_id=order.user_id)
    else:
        usages = usages.filter(guest_phone=guest_phone)
    if discount.max_usage_per_customer and usages.count() >= discount.max_usage_per_customer:
        raise ValidationError({"code": "سقف استفاده از این کد برای مشتری به پایان رسیده است."})

    order.discount_code_id = discount.pk
    order.discount = discount.calculate_discount(items_total)
    order.total_amount = items_total - order.discount + order.tax
    if not 0 <= order.total_amount <= MAX_ORDER_AMOUNT:
        raise ValidationError({"code": "مبلغ کل سفارش خارج از محدوده است."})
    order.save(update_fields=["discount_code_id", "discount", "total_amount", "updated_at"])
    DiscountCodeUsage.objects.create(
        discount_code=discount,
        order_id=order.pk,
        user_id=order.user_id,
        guest_phone=guest_phone,
        discount_amount=order.discount,
    )
    discount.current_usage += 1
    discount.save(update_fields=["current_usage", "updated_at"])
    return order


@transaction.atomic
def change_order_status(order_id, new_status, *, cafe_id=LEGACY_CAFE_ID):
    order = Order.objects.select_for_update().filter(pk=order_id, cafe_id=cafe_id).first()
    if order is None:
        raise NotFound()
    previous_status = order.status
    if previous_status == new_status:
        return previous_status
    if new_status not in STATUS_TRANSITIONS[previous_status]:
        raise ValidationError({"status": "این تغییر وضعیت مجاز نیست."})
    if new_status == "cancelled" and (
        order.payment_status == "paid"
        or order.payment_transactions.filter(status="pending").exists()
    ):
        raise ValidationError({"status": "ابتدا پرداخت سفارش را تعیین تکلیف کنید."})
    order.status = new_status
    order.served_at = timezone.now() if new_status == "served" else None
    order.save(update_fields=["status", "served_at", "updated_at"])
    OrderNotificationEvent.objects.get_or_create(
        order=order,
        notification_type=STATUS_NOTIFICATIONS[new_status],
    )
    return previous_status
