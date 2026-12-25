from enum import StrEnum

import requests
from celery import shared_task
from django.conf import settings

from orders.models import Order

from .models import Notification, NotificationTemplate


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


@shared_task
def send_order_notification(order_id, notification_type):
    """ارسال اطلاع‌رسانی برای وضعیت سفارش"""
    try:
        order = Order.objects.get(id=order_id)

        # دریافت قالب
        try:
            template = NotificationTemplate.objects.get(notification_type=notification_type)
        except NotificationTemplate.DoesNotExist:
            return False

        # تعیین گیرنده
        customer_phone = order.get_customer_phone()
        customer_name = order.get_customer_name()

        if not customer_phone:
            return False

        # ایجاد اطلاع‌رسانی برای پیامک
        notification = Notification.objects.create(
            notification_type=notification_type,
            channel='sms',
            user=order.user,
            guest_customer=order.guest_customer,
            order=order,
            title=template.sms_template[:50],
            message=template.sms_template.format(
                order_id=order.id,
                customer_name=customer_name,
                table_number=order.table.table_number
            )
        )

        # ارسال پیامک (کاوه نگار)
        success = send_sms(customer_phone, notification.message) == SMSResult.SENT

        if success:
            notification.is_sent = True
            notification.send_attempts = 1
            from django.utils import timezone
            notification.sent_at = timezone.now()
        else:
            notification.send_attempts += 1

        notification.save()
        return success

    except Exception as e:
        print(f"Error sending notification: {str(e)}")
        return False
