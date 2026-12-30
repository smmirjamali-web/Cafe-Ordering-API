from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import Cafe, CafeMembership, SubscriptionCheckout, SubscriptionPlan


@override_settings(
    SUBSCRIPTION_ZARINPAL_SANDBOX_MERCHANT_ID="sandbox-platform-test",
    SUBSCRIPTION_ZARINPAL_CALLBACK_ORIGIN="https://stage.example.test",
)
class SubscriptionPanelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user("09120000000", password="owner-test-password")
        cls.manager = get_user_model().objects.create_user("09120000001", password="manager-test-password")
        cls.north = Cafe.objects.create(name="کافه شمال", slug="north")
        cls.south = Cafe.objects.create(name="کافه جنوب", slug="south")
        CafeMembership.objects.create(cafe=cls.north, user=cls.owner, role=CafeMembership.Role.OWNER)
        CafeMembership.objects.create(cafe=cls.north, user=cls.manager)
        SubscriptionPlan.objects.create(slug="basic", name="پایه", duration_days=30, price_toman=50000)

    def setUp(self):
        cache.clear()
        self.login_url = reverse("cafe_panel:login")
        self.panel_url = reverse("cafe_panel:subscription", args=[self.north.slug])
        self.status_url = reverse("cafes:subscription", args=[self.north.slug])
        self.checkout_url = reverse("cafes:subscription-checkouts", args=[self.north.slug])
        self.callback_url = reverse("cafes:subscription-callback", args=[self.north.slug])

    def test_owner_session_opens_expired_panel_and_tenant_permissions_apply(self):
        client = Client(enforce_csrf_checks=True)
        self.assertRedirects(client.get(self.panel_url), f"{self.login_url}?next={self.panel_url}",
                             fetch_redirect_response=False)
        client.get(self.login_url)
        client.post(self.login_url, {"username": "۰۹۱۲۰۰۰۰۰۰۰", "password": "owner-test-password",
                                     "csrfmiddlewaretoken": client.cookies["csrftoken"].value})
        panel = client.get(self.panel_url)
        self.assertContains(panel, "مدیریت اشتراک")
        self.assertContains(panel, f'data-status-url="{self.status_url}"')
        self.assertContains(panel, f'data-checkouts-url="{self.checkout_url}"')
        self.assertIn("no-store", panel.headers["Cache-Control"])
        self.assertEqual(client.get(reverse("cafe_panel:subscription", args=[self.south.slug])).status_code, 404)
        self.assertFalse(client.get(self.status_url).json()["is_active"])
        self.assertEqual(client.post(self.checkout_url, {"plan": "basic"}).status_code, 403)

    def test_manager_login_does_not_create_panel_session(self):
        response = self.client.post(self.login_url, {"username": self.manager.phone_number,
                                                      "password": "manager-test-password"})
        self.assertContains(response, "دسترسی مالک کافه")
        self.assertNotIn("_auth_user_id", self.client.session)

    @patch("cafes.panel_views.ScopedRateThrottle.allow_request", return_value=False)
    @patch("cafes.panel_views.ScopedRateThrottle.wait", return_value=12)
    def test_panel_login_uses_authentication_throttle(self, wait, allow):
        response = self.client.post(self.login_url, {"username": self.owner.phone_number, "password": "anything"})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers["Retry-After"], "12")
        self.assertNotIn("_auth_user_id", self.client.session)

    @patch("requests.sessions.Session.post")
    def test_browser_checkout_returns_to_panel_and_json_clients_keep_the_api_response(self, gateway):
        gateway.side_effect = [
            Mock(ok=True, json=Mock(return_value={"data": {"code": 100, "authority": "panel-authority"}})),
            Mock(ok=True, json=Mock(return_value={"data": {"code": 100, "ref_id": 1234}})),
        ]
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        client.get(self.panel_url)
        checkout = client.post(
            self.checkout_url, {"plan": "basic"}, content_type="application/json",
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )
        self.assertEqual(checkout.status_code, 201, checkout.json())
        self.assertTrue(checkout.json()["payment_url"].startswith("https://sandbox.zarinpal.com/"))
        params = {"Authority": "panel-authority", "Status": "OK"}
        redirect = client.get(self.callback_url, params, HTTP_ACCEPT="text/html")
        self.assertRedirects(redirect, self.panel_url, fetch_redirect_response=False)
        self.assertContains(client.get(redirect["Location"]), "پرداخت تأیید شد")
        replay = client.get(self.callback_url, params, HTTP_ACCEPT="application/json")
        self.assertEqual(replay.json(), {"status": "paid", "ref_id": "1234", "already_verified": True})
        self.assertEqual(SubscriptionCheckout.objects.filter(cafe=self.north, status="paid").count(), 1)
        self.assertEqual(gateway.call_count, 2)

    def test_rejected_browser_callback_returns_to_panel_with_a_clear_message(self):
        self.client.force_login(self.owner)
        response = self.client.get(self.callback_url, {"Authority": "unknown", "Status": "NOK"},
                                   HTTP_ACCEPT="text/html", follow=True)
        self.assertContains(response, "پرداخت اشتراک تأیید نشد")
