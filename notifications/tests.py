from unittest.mock import patch

from django.test import TestCase

from orders.models import Order
from orders.services import change_order_status
from users.models import CustomUser

from .models import Notification, NotificationTemplate, OrderNotificationEvent
from .services import SMSResult
from .tasks import dispatch_order_notifications


class NotificationOutboxTests(TestCase):
    def setUp(self):
        self.customer = CustomUser.objects.create_user("09128800001")
        self.order = Order.objects.create(user=self.customer, delivery_method="delivery")
        NotificationTemplate.objects.create(
            notification_type="order_confirmed",
            sms_template="Order {order_id}: table {table_number}",
        )

    @patch("notifications.services.send_sms", return_value=SMSResult.SENT)
    def test_delivery_notification_has_no_table_and_is_sent_once(self, send):
        change_order_status(self.order.pk, "confirmed")
        change_order_status(self.order.pk, "confirmed")
        dispatch_order_notifications()
        dispatch_order_notifications()
        send.assert_called_once_with(self.customer.phone_number, f"Order {self.order.pk}: table —")
        self.assertTrue(Notification.objects.get(order=self.order).is_sent)
        self.assertEqual(OrderNotificationEvent.objects.get(order=self.order).status, "sent")

    @patch("notifications.services.send_sms", return_value=SMSResult.RETRY)
    def test_transient_failure_is_scheduled_with_backoff(self, send):
        change_order_status(self.order.pk, "confirmed")
        dispatch_order_notifications()
        dispatch_order_notifications()
        send.assert_called_once()
        event = OrderNotificationEvent.objects.get(order=self.order)
        self.assertEqual(event.status, "pending")
        self.assertEqual(event.attempts, 1)
        self.assertEqual(event.notification.error_message, "retry")

    @patch("notifications.services.send_sms")
    def test_sms_preference_is_honored(self, send):
        self.customer.notify_via_sms = False
        self.customer.save(update_fields=["notify_via_sms"])
        change_order_status(self.order.pk, "confirmed")
        dispatch_order_notifications()
        send.assert_not_called()
        self.assertEqual(OrderNotificationEvent.objects.get(order=self.order).status, "skipped")
