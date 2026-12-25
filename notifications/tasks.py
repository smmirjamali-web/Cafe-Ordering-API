import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from .models import OrderNotificationEvent
from .services import SMSResult, claim_notification, process_notification, send_sms

logger = logging.getLogger(__name__)


@shared_task(ignore_result=True)
def dispatch_order_notifications():
    status = OrderNotificationEvent.Status
    stale = OrderNotificationEvent.objects.filter(
        status=status.PROCESSING,
        claimed_at__lt=timezone.now() - timedelta(minutes=5),
    ).update(status=status.UNCERTAIN, last_error="worker_lease_expired")
    if stale:
        logger.warning("%s notification claims expired and require reconciliation", stale)
    for _ in range(50):
        event_id = claim_notification()
        if event_id is None:
            break
        process_notification(event_id)


@shared_task(bind=True, ignore_result=True, max_retries=2)
def deliver_phone_challenge(self, phone, code):
    result = send_sms(phone, f"کد تأیید کافه: {code}")
    if result == SMSResult.RETRY:
        raise self.retry(countdown=10, argsrepr="(<redacted>, <redacted>)")
    if result != SMSResult.SENT:
        logger.warning("Phone verification delivery ended as %s", result)


@shared_task(name="notifications.services.send_order_notification", ignore_result=True)
def enqueue_legacy_order_notification(order_id, notification_type):
    from orders.models import Order
    from orders.services import STATUS_NOTIFICATIONS

    kind = STATUS_NOTIFICATIONS.get(notification_type, notification_type)
    if (
        kind in {*STATUS_NOTIFICATIONS.values(), "payment_received"}
        and Order.objects.filter(pk=order_id).exists()
    ):
        OrderNotificationEvent.objects.get_or_create(order_id=order_id, notification_type=kind)


@shared_task(name="notifications.tasks.retry_failed_notifications", ignore_result=True)
def dispatch_legacy_notification_schedule():
    dispatch_order_notifications()
