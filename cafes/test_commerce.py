from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from discounts.models import DiscountCode, DiscountCodeUsage
from menu.models import Category, MenuItem, Table
from orders.models import Order, Payment
from payments.models import PaymentGatewayConfig, PaymentTransaction
from users.models import GuestCustomer

from .models import Cafe, CafeMembership


class CafeCommerceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        expiry = timezone.now() + timedelta(days=30)
        cls.north = Cafe.objects.create(name="North", slug="north", subscription_expires_at=expiry)
        cls.south = Cafe.objects.create(name="South", slug="south", subscription_expires_at=expiry)
        cls.customer = get_user_model().objects.create_user("09125550001")
        cls.north_owner = get_user_model().objects.create_user("09125550002")
        cls.south_owner = get_user_model().objects.create_user("09125550003")
        CafeMembership.objects.create(cafe=cls.north, user=cls.north_owner)
        CafeMembership.objects.create(cafe=cls.south, user=cls.south_owner)
        for cafe in (cls.north, cls.south):
            category = Category.objects.create(cafe=cafe, name="Coffee", slug="coffee")
            MenuItem.objects.create(category=category, name="Filter", price=50000)

    def setUp(self):
        cache.clear()
        self.north_client = APIClient()
        self.north_client.force_authenticate(self.north_owner)
        self.south_client = APIClient()
        self.south_client.force_authenticate(self.south_owner)
        self.customer_client = APIClient()
        self.customer_client.force_authenticate(self.customer)

    @staticmethod
    def endpoint(cafe, path):
        return f"/api/cafes/{cafe.slug}/{path}/"

    def create_order(self, cafe, *, client=None, **kwargs):
        client = self.customer_client if client is None else client
        item = MenuItem.objects.get(category__cafe=cafe)
        response = client.post(self.endpoint(cafe, "orders/orders"), {
            "items": [{"menu_item_id": item.pk, "quantity": 1}],
            **kwargs,
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return response.data["id"]

    def test_table_numbers_can_match_but_qr_codes_resolve_only_in_their_cafe(self):
        path = "menu/tables"
        north_url = self.endpoint(self.north, path)
        south_url = self.endpoint(self.south, path)
        self.assertEqual(self.north_client.post(south_url, {"table_number": 7}).status_code, 403)
        for client, url in [(self.north_client, north_url), (self.south_client, south_url)]:
            response = client.post(url, {"table_number": 7, "qr_code": "client-chosen"})
            self.assertEqual(response.status_code, 201, response.data)
            self.assertNotEqual(response.data["qr_code"], "client-chosen")
            self.assertEqual(client.post(url, {"table_number": 7}).status_code, 400)
        north_table = Table.objects.get(cafe=self.north, table_number=7)
        south_table = Table.objects.get(cafe=self.south, table_number=7)
        self.assertNotEqual(north_table.qr_code, south_table.qr_code)
        qr = self.north_client.get(f"{north_url}{north_table.pk}/generate_qr/")
        scan = f"{north_url}scan/{north_table.qr_code}/"
        self.assertEqual(qr.status_code, 200, qr.data)
        self.assertTrue(qr.data["qr_code"].startswith("data:image/png;base64,"))
        self.assertTrue(qr.data["scan_url"].endswith(scan))
        self.assertEqual(self.client.get(scan).json(), {"table_id": north_table.pk, "table_number": 7})
        self.assertEqual(self.client.get(f"{south_url}scan/{north_table.qr_code}/").status_code, 404)
        self.assertEqual(self.north_client.get(f"{north_url}{south_table.pk}/generate_qr/").status_code, 404)
        north_table.is_active = False
        north_table.save(update_fields=["is_active"])
        self.assertEqual(self.client.get(scan).status_code, 404)

    def test_order_creation_and_management_are_scoped_even_for_shared_accounts(self):
        north_table = Table.objects.create(cafe=self.north, table_number=7, qr_code="north-table")
        south_table = Table.objects.create(cafe=self.south, table_number=7, qr_code="south-table")
        north_id = self.create_order(self.north, table_id=north_table.pk)
        south_id = self.create_order(self.south, table_id=south_table.pk)
        url = self.endpoint(self.north, "orders/orders")
        north_item = MenuItem.objects.get(category__cafe=self.north)
        south_item = MenuItem.objects.get(category__cafe=self.south)
        for item, table in [(south_item, north_table), (north_item, south_table)]:
            response = self.customer_client.post(url, {
                "items": [{"menu_item_id": item.pk, "quantity": 1}], "table_id": table.pk,
            }, format="json")
            self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(Order.objects.count(), 2)
        self.assertEqual(self.customer_client.get(f"{url}{south_id}/").status_code, 404)
        north_orders = self.customer_client.get(url).data["results"]
        self.assertEqual([row["id"] for row in north_orders], [north_id])
        self.assertEqual(self.north_client.get(f"{url}{south_id}/").status_code, 404)
        self.assertEqual(self.north_client.get(f"{url}{north_id}/").status_code, 200)
        change = {"status": "confirmed"}
        self.assertEqual(self.north_client.patch(f"{url}{south_id}/update_status/", change).status_code, 404)
        self.assertEqual(self.north_client.patch(f"{url}{north_id}/update_status/", change).status_code, 200)
        self.assertEqual(Order.objects.get(pk=south_id).status, "pending")
        self.assertEqual(self.customer_client.get(f"/api/orders/orders/{north_id}/").status_code, 404)

    def test_guest_phone_reuse_and_coupon_usage_are_separate(self):
        guest = APIClient()
        north_id = self.create_order(self.north, client=guest, guest_phone="09125550100", guest_name="North guest")
        south_id = self.create_order(self.south, client=guest, guest_phone="09125550100", guest_name="South guest")
        self.assertEqual(GuestCustomer.objects.get(cafe=self.north).name, "North guest")
        self.assertEqual(GuestCustomer.objects.get(cafe=self.south).name, "South guest")
        self.assertNotEqual(Order.objects.get(pk=north_id).guest_customer_id,
                            Order.objects.get(pk=south_id).guest_customer_id)

        for cafe, client, amount in [(self.north, self.north_client, 10), (self.south, self.south_client, 20)]:
            url = self.endpoint(cafe, "discounts/codes")
            response = client.post(url, {"code": "SAME", "discount_value": amount, "current_usage": 99})
            self.assertEqual(response.status_code, 201, response.data)
            self.assertEqual(response.data["current_usage"], 0)
            self.assertEqual(client.post(url, {"code": "SAME", "discount_value": amount}).status_code, 400)
        DiscountCode.objects.create(cafe=self.south, code="SOUTHONLY", discount_value=10)
        self.assertEqual(self.client.post(self.endpoint(self.north, "discounts/codes/validate_code"),
                                          {"code": "SOUTHONLY", "order_amount": 50000}).status_code, 404)
        for cafe, client, order_id, total in [(self.north, self.north_client, north_id, 45000),
                                             (self.south, self.south_client, south_id, 40000)]:
            apply_url = self.endpoint(cafe, f"orders/orders/{order_id}/apply_discount")
            response = client.post(apply_url, {"code": "SAME"})
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(Decimal(response.data["total_amount"]), total)
            self.assertEqual(DiscountCodeUsage.objects.get(discount_code__cafe=cafe).order_id, order_id)
            self.assertEqual(DiscountCode.objects.get(cafe=cafe, code="SAME").current_usage, 1)
        self.assertEqual(len(self.north_client.get(self.endpoint(self.north, "discounts/usage")).data["results"]), 1)

    @override_settings(ZARINPAL_SANDBOX=True, ZARINPAL_SANDBOX_MERCHANT_ID="platform-sandbox")
    @patch("requests.sessions.Session.post")
    def test_misconfigured_cafe_gateway_cannot_use_another_cafes_callback_or_platform_merchant(self, post):
        order_id = self.create_order(self.north)
        config = PaymentGatewayConfig.objects.create(
            cafe=self.north, gateway_name="zarinpal", merchant_id="unused-live",
            sandbox_merchant_id="north-sandbox",
            callback_url=f"https://stage.example.test{self.endpoint(self.south, 'payments/transactions/callback')}",
        )
        url = self.endpoint(self.north, "payments/transactions/initiate")
        payload = {"order_id": order_id, "gateway": "zarinpal"}
        self.assertEqual(self.customer_client.post(url, payload).status_code, 400)
        config.callback_url = f"https://stage.example.test{self.endpoint(self.north, 'payments/transactions/callback')}"
        config.sandbox_merchant_id = ""
        config.save(update_fields=["callback_url", "sandbox_merchant_id"])
        self.assertEqual(self.customer_client.post(url, payload).status_code, 400)
        post.assert_not_called()
        self.assertFalse(PaymentTransaction.objects.filter(order_id=order_id).exists())

    @override_settings(
        ZARINPAL_SANDBOX=True, ZARINPAL_API_URL="https://sandbox.zarinpal.com/pg/v4",
        ZARINPAL_SANDBOX_MERCHANT_ID="legacy-sandbox", ZARINPAL_MERCHANT_ID="unused-live-setting",
    )
    @patch("requests.sessions.Session.post")
    def test_payments_use_the_correct_sandbox_merchant_callback_and_receipt(self, post):
        expected = {}
        orders = {}
        authorities = {}
        gateway_ids = {}
        calls = []

        def sandbox_response(url, *, json, timeout):
            self.assertTrue(url.startswith("https://sandbox.zarinpal.com/pg/v4/payment/"))
            calls.append((url.rsplit("/", 1)[-1], json))
            if url.endswith("/request.json"):
                for cafe_slug, (merchant, callback, authority) in expected.items():
                    if json["merchant_id"] == merchant:
                        self.assertEqual(json["callback_url"], callback, cafe_slug)
                        return Mock(ok=True, json=Mock(return_value={"data": {"code": 100, "authority": authority}}))
                self.fail("Payment request used an unexpected merchant")
            self.assertTrue(url.endswith("/verify.json"))
            merchant = next(merchant for merchant, _, authority in expected.values() if authority == json["authority"])
            self.assertEqual(json["merchant_id"], merchant)
            self.assertEqual(json["amount"], 50000)
            return Mock(ok=True, json=Mock(return_value={"data": {"code": 100, "ref_id": f"ref-{merchant}"}}))

        post.side_effect = sandbox_response
        for cafe in [self.north, self.south]:
            callback = f"https://stage.example.test{self.endpoint(cafe, 'payments/transactions/callback')}"
            merchant = f"test-{cafe.slug}"
            authority = f"authority-{cafe.slug}"
            expected[cafe.slug] = (merchant, callback, authority)
            config = PaymentGatewayConfig.objects.create(
                cafe=cafe, gateway_name="zarinpal", merchant_id=f"unused-live-{cafe.slug}",
                sandbox_merchant_id=merchant, callback_url=callback,
            )
            gateway_ids[cafe.slug] = config.pk
            order_id = self.create_order(cafe)
            orders[cafe.slug] = order_id
            result = self.customer_client.post(self.endpoint(cafe, "payments/transactions/initiate"), {
                "order_id": order_id, "gateway": "zarinpal",
            })
            self.assertEqual(result.status_code, 200, result.data)
            self.assertEqual(result.data["authority"], authority)
            self.assertTrue(result.data["payment_url"].startswith("https://sandbox.zarinpal.com/"))
            authorities[cafe.slug] = authority

        self.assertEqual(self.client.get(self.endpoint(self.north, f"payments/gateways/{gateway_ids['south']}")).status_code, 404)
        forbidden = self.customer_client.post(self.endpoint(self.north, "payments/transactions/initiate"), {
            "order_id": orders["south"], "gateway": "zarinpal",
        })
        self.assertEqual(forbidden.status_code, 404)
        wrong = {"Authority": authorities["south"], "Status": "OK"}
        self.assertEqual(self.client.get(self.endpoint(self.north, "payments/transactions/callback"), wrong).status_code, 400)
        self.assertEqual(self.client.get("/api/payments/transactions/callback/", wrong).status_code, 400)
        self.assertEqual(len(calls), 2)
        self.assertEqual(Payment.objects.count(), 0)

        PaymentGatewayConfig.objects.filter(pk=gateway_ids["north"]).update(sandbox_merchant_id="rotated-test-merchant")
        for cafe in [self.north, self.south]:
            if cafe == self.north:
                Cafe.objects.filter(pk=cafe.pk).update(subscription_expires_at=timezone.now() - timedelta(seconds=1))
                self.assertEqual(self.customer_client.get(self.endpoint(cafe, "orders/payments")).status_code, 404)
            callback_url = self.endpoint(cafe, "payments/transactions/callback")
            params = {"Authority": authorities[cafe.slug], "Status": "OK"}
            first = self.client.get(callback_url, params)
            repeat = self.client.get(callback_url, params)
            self.assertEqual(first.status_code, 200, first.json())
            self.assertEqual(repeat.status_code, 200, repeat.json())
            self.assertFalse(first.json()["already_verified"])
            self.assertTrue(repeat.json()["already_verified"])
            self.assertEqual(first.json()["ref_id"], repeat.json()["ref_id"])
            receipt = Payment.objects.get(order_id=orders[cafe.slug])
            if cafe == self.north:
                Cafe.objects.filter(pk=cafe.pk).update(subscription_expires_at=cafe.subscription_expires_at)
            self.assertEqual(self.customer_client.get(self.endpoint(cafe, f"orders/payments/{receipt.pk}")).status_code, 200)
        self.assertEqual(len(calls), 4)
        self.assertEqual(Payment.objects.count(), 2)
        self.assertEqual(PaymentTransaction.objects.filter(status="success").count(), 2)
        south_receipt = Payment.objects.get(order_id=orders["south"])
        south_tx = PaymentTransaction.objects.get(order_id=orders["south"])
        self.assertEqual(self.north_client.get(self.endpoint(self.north, f"orders/payments/{south_receipt.pk}")).status_code, 404)
        self.assertEqual(self.customer_client.get(self.endpoint(self.north, f"payments/transactions/{south_tx.pk}")).status_code, 404)
