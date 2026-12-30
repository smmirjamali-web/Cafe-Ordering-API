from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest import skipUnless
from unittest.mock import patch

from django.db import close_old_connections, connection
from django.test import TransactionTestCase
from rest_framework.exceptions import ValidationError

from cafes.models import LEGACY_CAFE_ID, Cafe
from discounts.models import DiscountCode, DiscountCodeUsage
from menu.models import Category, MenuItem
from payments.models import PaymentGatewayConfig
from payments.services import initiate_payment
from users.models import CustomUser

from .models import Order, OrderItem
from .services import apply_order_discount


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
class DiscountConcurrencyTests(TransactionTestCase):
    def setUp(self):
        user = CustomUser.objects.create_user(phone_number="09127700001")
        cafe, _ = Cafe.objects.get_or_create(
            pk=LEGACY_CAFE_ID, defaults={"slug": "shahin", "name": "Shahin Café"},
        )
        category = Category.objects.create(cafe=cafe, slug="coffee", name="Coffee")
        menu_item = MenuItem.objects.create(category=category, name="Filter", price=1000)
        self.order = Order.objects.create(user=user, total_amount=1000)
        OrderItem.objects.create(order=self.order, menu_item=menu_item, price=1000)
        self.discount = DiscountCode.objects.create(code="COFFEE10", discount_value=10)

    def test_concurrent_requests_record_one_discount(self):
        barrier = Barrier(2, timeout=5)

        def apply():
            close_old_connections()
            try:
                barrier.wait()
                return apply_order_discount(self.order.pk, self.discount.code).discount
            except ValidationError:
                return None
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(apply)
            second = pool.submit(apply)
            results = [first.result(timeout=10), second.result(timeout=10)]

        self.assertCountEqual(results, [100, None])
        self.order.refresh_from_db()
        self.discount.refresh_from_db()
        self.assertEqual(self.order.total_amount, 900)
        self.assertEqual(self.order.discount, 100)
        self.assertEqual(self.order.discount_code_id, self.discount.pk)
        self.assertEqual(self.discount.current_usage, 1)
        self.assertEqual(DiscountCodeUsage.objects.filter(order_id=self.order.pk).count(), 1)

    def test_pending_payment_freezes_the_order_amount(self):
        gateway_reached = Event()
        release_gateway = Event()
        config = PaymentGatewayConfig.objects.create(
            gateway_name="zarinpal",
            merchant_id="test-merchant",
            callback_url="https://example.test/callback",
        )

        def request_gateway(*args):
            gateway_reached.set()
            if not release_gateway.wait(timeout=10):
                raise TimeoutError("Test did not release the mocked gateway")
            return {
                "success": True,
                "authority": "test-authority",
                "payment_url": "https://example.test/pay",
            }

        def start_payment():
            close_old_connections()
            try:
                return initiate_payment(self.order.pk, config.gateway_name, config.callback_url)
            finally:
                connection.close()

        with patch(
            "payments.services.ZarinpalGateway.request_payment", side_effect=request_gateway
        ):
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(start_payment)
                try:
                    self.assertTrue(gateway_reached.wait(timeout=5))
                    with self.assertRaises(ValidationError):
                        apply_order_discount(self.order.pk, self.discount.code)
                finally:
                    release_gateway.set()
                self.assertTrue(future.result(timeout=10)["success"])
        self.order.refresh_from_db()
        self.assertEqual(self.order.total_amount, 1000)
        self.assertEqual(self.order.payment_transactions.get().amount, 1000)
