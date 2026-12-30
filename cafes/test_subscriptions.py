from datetime import timedelta
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from orders.models import Payment

from .models import Cafe, CafeMembership, SubscriptionCheckout, SubscriptionPlan


@override_settings(
    ZARINPAL_SANDBOX=True,
    ZARINPAL_SANDBOX_MERCHANT_ID="order-merchant",
    SUBSCRIPTION_ZARINPAL_SANDBOX_MERCHANT_ID="platform-subscription-sandbox",
    SUBSCRIPTION_ZARINPAL_CALLBACK_ORIGIN="https://stage.example.test",
)
class SubscriptionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.north = Cafe.objects.create(
            name="North", slug="north", subscription_expires_at=timezone.now() - timedelta(days=1),
        )
        cls.south = Cafe.objects.create(name="South", slug="south")
        cls.owner = get_user_model().objects.create_user("09125550101")
        cls.manager = get_user_model().objects.create_user("09125550102")
        CafeMembership.objects.create(cafe=cls.north, user=cls.owner, role=CafeMembership.Role.OWNER)
        CafeMembership.objects.create(cafe=cls.north, user=cls.manager, role=CafeMembership.Role.MANAGER)
        CafeMembership.objects.create(cafe=cls.south, user=cls.manager, role=CafeMembership.Role.OWNER)
        cls.basic = SubscriptionPlan.objects.create(slug="basic", name="Basic", price_toman=100000, duration_days=30)
        cls.pro = SubscriptionPlan.objects.create(slug="pro", name="Pro", price_toman=200000, duration_days=60)
        SubscriptionPlan.objects.create(slug="hidden", name="Hidden", price_toman=10, duration_days=1, is_active=False)

    def setUp(self):
        cache.clear()
        self.owner_client = APIClient()
        self.owner_client.force_authenticate(self.owner)
        self.manager_client = APIClient()
        self.manager_client.force_authenticate(self.manager)

    @staticmethod
    def url(name, cafe_slug="north", **kwargs):
        return reverse(f"cafes:subscription{name}", kwargs={"cafe_slug": cafe_slug, **kwargs})

    def checkout(self, plan="basic", **payload):
        return self.owner_client.post(self.url("-checkouts"), {"plan": plan, **payload}, format="json")

    def callback(self, authority, *, cafe_slug="north", status="OK"):
        return self.client.get(self.url("-callback", cafe_slug), {
            "Authority": authority, "Status": status, "amount": "1",
        })

    @staticmethod
    def provider(data):
        return Mock(ok=True, json=Mock(return_value={"data": data}))

    def test_only_an_owner_can_manage_subscription_after_expiry(self):
        url = self.url("")
        overview = self.owner_client.get(url)
        self.assertEqual(overview.status_code, 200)
        self.assertFalse(overview.data["is_active"])
        self.assertIsNone(overview.data["current_plan"])
        self.assertEqual([plan["slug"] for plan in overview.data["available_plans"]], ["basic", "pro"])
        self.assertEqual(self.manager_client.get(url).status_code, 403)
        self.assertEqual(self.owner_client.get(self.url("", "south")).status_code, 403)
        self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.checkout("hidden").status_code, 404)

    @patch("requests.sessions.Session.post")
    def test_payment_uses_server_price_and_platform_merchant_then_applies_period_once(self, post):
        post.side_effect = [
            self.provider({"code": 100, "authority": "basic-authority"}),
            self.provider({"code": 100, "ref_id": 125}),
        ]
        started = self.checkout(price_toman=1, duration_days=1000, cafe="south")
        self.assertEqual(started.status_code, 201, started.data)
        self.assertEqual(started.data["price_toman"], 100000)
        self.assertEqual(started.data["duration_days"], 30)
        self.assertEqual(self.checkout().status_code, 200)
        self.assertEqual(self.checkout("pro").status_code, 409)
        self.assertEqual(self.callback("basic-authority", cafe_slug="south").status_code, 404)
        self.assertEqual(self.callback("unknown").status_code, 404)
        self.assertEqual(self.manager_client.post(
            self.url("-verify", "south", checkout_id=started.data["id"]),
        ).status_code, 404)
        self.assertEqual(post.call_count, 1)
        request_url, args = post.call_args.args[0], post.call_args.kwargs["json"]
        self.assertEqual(request_url, "https://sandbox.zarinpal.com/pg/v4/payment/request.json")
        self.assertEqual(args["merchant_id"], "platform-subscription-sandbox")
        self.assertEqual(args["amount"], 100000)
        self.assertEqual(args["callback_url"], "https://stage.example.test" + self.url("-callback"))

        self.basic.price_toman = 300000
        self.basic.duration_days = 3
        self.basic.save()
        with override_settings(SUBSCRIPTION_ZARINPAL_SANDBOX_MERCHANT_ID="rotated-subscription-sandbox"):
            first = self.callback("basic-authority")
        duplicate = self.callback("basic-authority")
        self.assertEqual(first.status_code, 200, first.json())
        self.assertEqual(first.json(), {"status": "paid", "ref_id": "125", "already_verified": False})
        self.assertTrue(duplicate.json()["already_verified"])
        self.assertEqual(post.call_count, 2)
        verify_args = post.call_args.kwargs["json"]
        self.assertEqual(verify_args["amount"], 100000)
        self.assertEqual(verify_args["merchant_id"], "platform-subscription-sandbox")

        self.north.refresh_from_db()
        paid = SubscriptionCheckout.objects.get(pk=started.data["id"])
        self.assertEqual(paid.ends_at - paid.starts_at, timedelta(days=30))
        self.assertEqual(self.north.subscription_expires_at, paid.ends_at)
        self.south.refresh_from_db()
        self.assertIsNone(self.south.subscription_expires_at)
        self.assertEqual(self.owner_client.get(self.url("")).data["current_plan"]["plan"], "basic")
        self.assertEqual(self.client.get(reverse("cafes:branding", args=[self.north.slug])).status_code, 200)
        self.assertFalse(Payment.objects.exists())

    @patch("requests.sessions.Session.post")
    def test_renewal_and_plan_change_queue_after_current_paid_time(self, post):
        post.side_effect = [
            self.provider({"code": 100, "authority": "one"}), self.provider({"code": 100, "ref_id": 11}),
            self.provider({"code": 100, "authority": "two"}), self.provider({"code": 100, "ref_id": 12}),
            self.provider({"code": 100, "authority": "three"}), self.provider({"code": 100, "ref_id": 13}),
        ]
        first = self.checkout()
        self.assertEqual(self.callback("one").status_code, 200)
        second = self.checkout()
        verify = self.owner_client.post(self.url("-verify", checkout_id=second.data["id"]))
        self.assertEqual(verify.status_code, 200, verify.data)
        third = self.checkout("pro")
        self.assertEqual(self.callback("three").status_code, 200)
        first_term, renewed, change = [
            SubscriptionCheckout.objects.get(pk=row.data["id"]) for row in (first, second, third)
        ]
        self.assertEqual(renewed.starts_at, first_term.ends_at)
        self.assertEqual(change.starts_at, renewed.ends_at)
        status = self.owner_client.get(self.url("")).data
        self.assertEqual(status["current_plan"]["plan"], "basic")
        self.assertEqual([term["plan"] for term in status["scheduled_plans"]], ["basic", "pro"])
        self.assertEqual(status["scheduled_plans"][-1]["ends_at"], status["expires_at"])

    @patch("requests.sessions.Session.post")
    def test_cancelled_attempt_does_not_extend_subscription_and_allows_retry(self, post):
        post.side_effect = [
            self.provider({"code": 100, "authority": "cancelled"}),
            self.provider({"code": -51}),
            self.provider({"code": 100, "authority": "later"}),
            self.provider({"code": 100, "ref_id": 91}),
        ]
        before = self.north.subscription_expires_at
        first = self.checkout()
        self.assertEqual(self.callback("cancelled", status="NOK").status_code, 400)
        self.north.refresh_from_db()
        self.assertEqual(self.north.subscription_expires_at, before)
        self.assertEqual(SubscriptionCheckout.objects.get(pk=first.data["id"]).status, "failed")
        self.assertEqual(self.checkout("pro").status_code, 201)
        self.assertEqual(self.callback("later").status_code, 200)
        self.assertEqual(SubscriptionCheckout.objects.filter(status="paid").count(), 1)

    @patch("requests.sessions.Session.post")
    def test_late_gateway_confirmation_can_settle_a_previous_attempt(self, post):
        post.side_effect = [
            self.provider({"code": 100, "authority": "late"}), self.provider({"code": -51}),
            self.provider({"code": 100, "authority": "open"}), self.provider({"code": 100, "ref_id": 77}),
        ]
        first = self.checkout()
        self.assertEqual(self.callback("late", status="NOK").status_code, 400)
        second = self.checkout("pro")
        self.assertEqual(second.status_code, 201)
        self.assertEqual(self.callback("late").status_code, 200)
        self.assertEqual(SubscriptionCheckout.objects.get(pk=first.data["id"]).status, "paid")
        self.assertEqual(SubscriptionCheckout.objects.get(pk=second.data["id"]).status, "pending")

    @override_settings(SUBSCRIPTION_ZARINPAL_SANDBOX_MERCHANT_ID="")
    @patch("requests.sessions.Session.post")
    def test_unconfigured_platform_gateway_does_not_fall_back_to_order_gateway(self, post):
        self.assertEqual(self.checkout().status_code, 503)
        post.assert_not_called()
        self.assertFalse(SubscriptionCheckout.objects.exists())
