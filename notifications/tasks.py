import logging

from celery import shared_task
from django.utils import timezone

from .models import Notification
from .services import SMSResult, send_sms

logger = logging.getLogger(__name__)


@shared_task
def retry_failed_notifications():
    """تلاش دوباره برای ارسال اطلاع‌رسانی‌های ناموفق"""
    failed_notifications = Notification.objects.filter(
        is_sent=False,
        send_attempts__lt=3
    )

    for notification in failed_notifications:
        recipient = notification.get_recipient()
        if recipient:
            success = send_sms(recipient, notification.message) == SMSResult.SENT

            if success:
                notification.is_sent = True
                notification.sent_at = timezone.now()

            notification.send_attempts += 1
            notification.last_attempt_at = timezone.now()
            notification.save()

@shared_task(bind=True, ignore_result=True, max_retries=2)
def deliver_phone_challenge(self, phone, code):
    result = send_sms(phone, f"کد تأیید کافه: {code}")
    if result == SMSResult.RETRY:
        raise self.retry(countdown=10, argsrepr="(<redacted>, <redacted>)")
    if result != SMSResult.SENT:
        logger.warning("Phone verification delivery ended as %s", result)
