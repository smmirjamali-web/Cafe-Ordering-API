from datetime import timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from menu.models import Category, MenuItem, Table
from notifications.models import NotificationTemplate, OrderNotificationEvent
from notifications.services import SMSResult, process_notification
from orders.models import Order, OrderItem
from users.models import GuestCustomer

from .models import Cafe, CafeDomain, CafeMembership, SubscriptionCheckout, SubscriptionPlan
from .tests import uploaded_image


class CafePlatformTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        expiry = timezone.now() + timedelta(days=30)
        cls.north = Cafe.objects.create(name="North", slug="north", subscription_expires_at=expiry, font="naskh")
        cls.south = Cafe.objects.create(name="South", slug="south", subscription_expires_at=expiry, font="system")
        cls.north_category = Category.objects.create(cafe=cls.north, name="North Menu", slug="coffee")
        cls.south_category = Category.objects.create(cafe=cls.south, name="South Menu", slug="coffee")
        cls.north_item = MenuItem.objects.create(category=cls.north_category, name="North Coffee", price=50)
        cls.south_item = MenuItem.objects.create(category=cls.south_category, name="South Coffee", price=60)
        cls.owner = get_user_model().objects.create_user("09125550130")
        cls.employee = get_user_model().objects.create_user("09125550131")
        cls.other = get_user_model().objects.create_user("09125550132")
        CafeMembership.objects.create(cafe=cls.north, user=cls.owner, role=CafeMembership.Role.OWNER)
        CafeMembership.objects.create(cafe=cls.north, user=cls.employee, role=CafeMembership.Role.EMPLOYEE)

    def setUp(self):
        cache.clear()
        self.owner_client = APIClient()
        self.owner_client.force_authenticate(self.owner)
        self.employee_client = APIClient()
        self.employee_client.force_authenticate(self.employee)

    @override_settings(CAFE_DOMAIN_ROUTING=True, ALLOWED_HOSTS=["testserver", "n.example.test", "s.example.test"])
    def test_shared_storefront_and_host_mapping(self):
        CafeDomain.objects.create(cafe=self.north, hostname="n.example.test", is_active=True)
        CafeDomain.objects.create(cafe=self.south, hostname="s.example.test", is_active=True)
        response = self.client.get("/", HTTP_HOST="n.example.test")
        self.assertContains(response, 'data-font="naskh"')
        self.assertContains(response, "North Coffee")
        self.assertNotContains(response, "South Coffee")
        self.assertContains(self.client.get("/", HTTP_HOST="s.example.test"), "South Coffee")
        self.assertEqual(self.client.get("/c/south/", HTTP_HOST="n.example.test").status_code, 404)
        self.assertEqual(self.client.get("/api/cafes/south/", HTTP_HOST="n.example.test").status_code, 404)
        self.assertEqual(self.client.get("/api/orders/orders/", HTTP_HOST="n.example.test").status_code, 404)
        table = Table.objects.create(cafe=self.north, table_number=7, qr_code="north-table")
        self.assertContains(self.client.get(f"/c/north/t/{table.qr_code}/"), "میز 7")
        self.assertEqual(self.client.get(f"/c/south/t/{table.qr_code}/").status_code, 404)
        qr = self.owner_client.get(f"/api/cafes/north/menu/tables/{table.pk}/generate_qr/")
        self.assertTrue(qr.data["storefront_url"].endswith(f"/c/north/t/{table.qr_code}/"))
        CafeDomain.objects.filter(cafe=self.north).update(is_active=False)
        self.assertEqual(self.client.get("/", HTTP_HOST="n.example.test").status_code, 404)

    def test_owner_can_add_employee_but_employee_only_operates_orders_and_tables(self):
        members_url = "/api/cafes/north/members/"
        self.assertEqual(self.employee_client.get(members_url).status_code, 403)
        self.assertEqual(self.owner_client.post(members_url, {"role": "owner", "phone_number": self.other.phone_number}).status_code, 400)
        response = self.owner_client.post(members_url, {"role": "employee", "phone_number": self.other.phone_number})
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.owner_client.patch(f"{members_url}{response.data['id']}/", {"role": "manager"}).status_code, 200)
        order = Order.objects.create(cafe=self.north)
        other_order = Order.objects.create(cafe=self.south)
        prefix = "/api/cafes/north"
        self.assertEqual(self.employee_client.get(f"{prefix}/orders/orders/{order.pk}/").status_code, 200)
        self.assertEqual(self.employee_client.get(f"{prefix}/orders/orders/{other_order.pk}/").status_code, 404)
        self.assertEqual(self.employee_client.patch(
            f"{prefix}/orders/orders/{order.pk}/update_status/", {"status": "confirmed"},
        ).status_code, 200)
        self.assertEqual(self.employee_client.delete(f"{prefix}/orders/orders/{order.pk}/").status_code, 403)
        self.assertEqual(self.employee_client.get(f"{prefix}/menu/tables/").status_code, 200)
        self.assertEqual(self.employee_client.post(f"{prefix}/menu/tables/", {"table_number": 8}).status_code, 403)
        self.assertEqual(self.employee_client.get(f"{prefix}/notifications/templates/").status_code, 403)
        self.assertEqual(self.employee_client.get(f"{prefix}/subscription/").status_code, 403)

    def test_owner_updates_branding_for_only_their_cafe(self):
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            response = self.owner_client.patch("/api/cafes/north/", {
                "logo": uploaded_image(), "font": "naskh", "contact_phone": "02100000000",
                "contact_email": "north@example.test", "address": "North address",
            }, format="multipart")
            self.assertEqual(response.status_code, 200, response.data)
            path = f"/media/cafes/{self.north.pk}/branding/"
            self.assertIn(path, response.data["logo"])
            storefront = self.client.get("/c/north/")
            self.assertContains(storefront, path)
            self.assertContains(storefront, "north@example.test")
            self.assertNotContains(self.client.get("/c/south/"), path)
            self.assertEqual(self.owner_client.patch("/api/cafes/south/", {"font": "naskh"}).status_code, 403)

    def test_active_plan_snapshot_enforces_limits_and_features(self):
        now = timezone.now()
        plan = SubscriptionPlan.objects.create(
            slug="limited", name="Limited", price_toman=50000, duration_days=10,
            max_menu_items=1, max_tables=1, max_staff=1,
            allows_ordering=False, allows_online_payments=False,
        )
        SubscriptionCheckout.objects.create(
            cafe=self.north, plan=plan, plan_name=plan.name, price_toman=plan.price_toman,
            duration_days=plan.duration_days, status="paid", paid_at=now, starts_at=now,
            ends_at=now + timedelta(days=10), authority="plan-fixture", gateway_reference="ref-fixture",
            entitlement_snapshot=plan.entitlements(),
        )
        plan.max_tables = 10
        plan.allows_ordering = True
        plan.save()
        prefix = "/api/cafes/north"
        status = self.owner_client.get(f"{prefix}/subscription/").data
        self.assertEqual(status["status"], "active")
        self.assertEqual(status["entitlements"]["max_tables"], 1)
        self.assertEqual(self.owner_client.post(f"{prefix}/menu/tables/", {"table_number": 1}).status_code, 201)
        self.assertEqual(self.owner_client.post(f"{prefix}/menu/tables/", {"table_number": 2}).status_code, 409)
        new_item = self.owner_client.post(f"{prefix}/menu/items/", {
            "name": "New coffee", "description": "Fresh", "price": 40,
            "category": self.north_category.pk, "image": uploaded_image(),
        })
        self.assertEqual(new_item.status_code, 409)
        self.assertEqual(self.owner_client.post(
            f"{prefix}/members/", {"role": "employee", "phone_number": self.other.phone_number},
        ).status_code, 409)
        self.assertEqual(self.client.post(f"{prefix}/orders/orders/", {
            "guest_phone": "09125550140", "items": [{"menu_item_id": self.north_item.pk, "quantity": 1}],
        }, content_type="application/json").status_code, 403)
        order = Order.objects.create(cafe=self.north, user=self.owner, total_amount=50000)
        self.assertEqual(self.owner_client.post(f"{prefix}/payments/transactions/initiate/", {
            "order_id": order.pk, "gateway": "zarinpal",
        }).status_code, 403)
        self.assertNotContains(self.client.get("/c/north/"), "ثبت سفارش")
        Cafe.objects.filter(pk=self.north.pk).update(is_active=False)
        self.assertEqual(self.owner_client.get(f"{prefix}/subscription/").data["status"], "suspended")

    @patch("notifications.services.send_sms", return_value=SMSResult.SENT)
    def test_template_lookup_uses_only_the_orders_cafe(self, send_sms):
        for cafe, name in [(self.north, "North"), (self.south, "South")]:
            template = NotificationTemplate.objects.create(
                cafe=cafe, notification_type="order_confirmed", sms_template=f"{name} {{order_id}}",
            )
            if cafe == self.south:
                self.assertEqual(self.owner_client.get(f"/api/cafes/north/notifications/templates/{template.pk}/").status_code, 404)
            order = Order.objects.create(cafe=cafe, user=self.owner)
            event = OrderNotificationEvent.objects.create(
                order=order, notification_type="order_confirmed", status="processing",
            )
            process_notification(event.pk)
            send_sms.assert_called_with(self.owner.phone_number, f"{name} {order.pk}")

    def test_database_rejects_cross_cafe_order_relationships(self):
        table = Table.objects.create(cafe=self.south, table_number=4, qr_code="south-table")
        guest = GuestCustomer.objects.create(cafe=self.south, phone_number="09125550141", name="South guest")
        for wrong_link in [{"table": table}, {"guest_customer": guest}]:
            with self.assertRaises(IntegrityError), transaction.atomic():
                Order.objects.create(cafe=self.north, **wrong_link)
        order = Order.objects.create(cafe=self.north)
        with self.assertRaises(IntegrityError), transaction.atomic():
            OrderItem.objects.create(order=order, menu_item=self.south_item, price=60)

    def test_readiness_and_correlation_id(self):
        ready = self.client.get(reverse("health-ready"))
        self.assertEqual(ready.json(), {"status": "ok"})
        self.assertRegex(ready.headers["X-Request-ID"], r"^[a-f0-9]{32}$")
        with patch("config.health.cache.get", side_effect=ConnectionError), self.assertLogs("config.health"):
            failure = self.client.get(reverse("health-ready"))
        self.assertEqual(failure.status_code, 503)
        self.assertEqual(failure.json(), {"status": "unavailable"})
