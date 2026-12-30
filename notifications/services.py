import logging
from datetime import timedelta
from enum import StrEnum
from string import Formatter

import requests
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Notification, NotificationTemplate, OrderNotificationEvent

logger = logging.getLogger(__name__)


class SMSResult(StrEnum):
    SENT = "sent"
    RETRY = "retry"
    REJECTED = "rejected"
    UNCERTAIN = "uncertain"
    UNCONFIGURED = "unconfigured"


def send_sms(phone_number, message):
    api_key = settings.KAVEH_NEGAR_API_KEY
    sender = settings.KAVEH_NEGAR_SENDER
    if not api_key or not sender:
        return SMSResult.UNCONFIGURED

    try:
        response = requests.post(
            f"https://api.kavenegar.com/v1/{api_key}/sms/send.json",
            data={"receptor": phone_number, "message": message, "sender": sender},
            timeout=(3, 8),
        )
    except requests.ConnectTimeout:
        return SMSResult.RETRY
    except requests.RequestException:
        return SMSResult.UNCERTAIN
    if response.status_code == 429:
        return SMSResult.RETRY
    if response.status_code >= 500:
        return SMSResult.UNCERTAIN
    if not response.ok:
        return SMSResult.REJECTED
    try:
        result = response.json()
        if result["return"]["status"] == 200 and result["entries"]:
            return SMSResult.SENT
    except ValueError, KeyError, TypeError:
        return SMSResult.UNCERTAIN
    return SMSResult.REJECTED


def render_sms_template(template, values):
    parts = []
    for literal, field_name, format_spec, conversion in Formatter().parse(template):
        parts.append(literal)
        if field_name is None:
            continue
        if field_name not in values or format_spec or conversion:
            raise ValueError("Unsupported SMS template placeholder")
        parts.append(str(values[field_name]))
    return "".join(parts)


@transaction.atomic
def claim_notification():
    status = OrderNotificationEvent.Status
    event = (
        OrderNotificationEvent.objects.select_for_update(skip_locked=True)
        .filter(status=status.PENDING, available_at__lte=timezone.now())
        .order_by("available_at", "pk")
        .first()
    )
    if event is None:
        return None
    event.status = status.PROCESSING
    event.claimed_at = timezone.now()
    event.attempts += 1
    event.save(update_fields=["status", "claimed_at", "attempts"])
    return event.pk


def process_notification(event_id):
    status = OrderNotificationEvent.Status
    event = (
        OrderNotificationEvent.objects.select_related(
            "order__user",
            "order__guest_customer",
            "order__table",
            "notification",
        )
        .filter(pk=event_id, status=status.PROCESSING)
        .first()
    )
    if event is None:
        return
    order = event.order
    phone = order.get_customer_phone()
    if not phone or (order.user_id and not order.user.notify_via_sms):
        finish_notification(event, status.SKIPPED, "sms_disabled_or_missing_phone")
        return
    if event.notification_id:
        message = event.notification.message
    else:
        template = NotificationTemplate.objects.filter(
            cafe_id=order.cafe_id, notification_type=event.notification_type,
        ).first()
        if template is None:
            finish_notification(event, status.FAILED, "missing_template")
            return
        try:
            message = render_sms_template(
                template.sms_template,
                {
                    "order_id": order.pk,
                    "customer_name": order.get_customer_name(),
                    "table_number": order.table.table_number if order.table_id else "—",
                },
            )
        except ValueError:
            finish_notification(event, status.FAILED, "invalid_template")
            return
        with transaction.atomic():
            event.notification = Notification.objects.create(
                notification_type=event.notification_type,
                channel="sms",
                order=order,
                user_id=order.user_id,
                guest_customer_id=order.guest_customer_id,
                title=message[:50],
                message=message,
            )
            event.save(update_fields=["notification"])
    result = send_sms(phone, message)
    if result == SMSResult.SENT:
        finish_notification(event, status.SENT)
    elif result == SMSResult.RETRY and event.attempts < 3:
        finish_notification(event, status.PENDING, result)
    elif result == SMSResult.UNCERTAIN:
        finish_notification(event, status.UNCERTAIN, result)
    else:
        finish_notification(event, status.FAILED, result)


@transaction.atomic
def finish_notification(event, state, error=""):
    status = OrderNotificationEvent.Status
    now = timezone.now()
    updated = OrderNotificationEvent.objects.filter(
        pk=event.pk,
        status=status.PROCESSING,
        claimed_at=event.claimed_at,
    ).update(
        status=state, last_error=error, available_at=now + timedelta(seconds=30 * 2**event.attempts)
    )
    if not updated:
        return
    if event.notification_id:
        Notification.objects.filter(pk=event.notification_id).update(
            send_attempts=event.attempts,
            last_attempt_at=now,
            error_message=error,
            is_sent=state == status.SENT,
            sent_at=now if state == status.SENT else None,
        )
    if error and state != status.SKIPPED:
        logger.warning(
            "SMS delivery event %s for order %s ended as %s (%s)",
            event.pk,
            event.order_id,
            state,
            error,
        )
