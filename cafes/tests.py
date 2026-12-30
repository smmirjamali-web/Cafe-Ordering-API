from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from menu.models import Category, MenuItem
from orders.models import Order

from .models import Cafe, CafeMembership


def uploaded_image():
    image = BytesIO()
    Image.new("RGB", (1, 1)).save(image, format="PNG")
    return SimpleUploadedFile("fixture.png", image.getvalue(), content_type="image/png")


class CafeIsolationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.expiry = timezone.now() + timedelta(days=30)
        cls.north = Cafe.objects.create(slug="north", name="North", subscription_expires_at=cls.expiry)
        cls.south = Cafe.objects.create(slug="south", name="South", subscription_expires_at=cls.expiry)
        cls.north_category = Category.objects.create(cafe=cls.north, name="North coffee", slug="coffee")
        cls.south_category = Category.objects.create(cafe=cls.south, name="South coffee", slug="coffee")
        cls.north_item = MenuItem.objects.create(category=cls.north_category, name="North coffee", price=45)
        cls.south_item = MenuItem.objects.create(category=cls.south_category, name="South coffee", price=55)
        cls.owner = get_user_model().objects.create_user("09120000001", "test-password")
        cls.staff = get_user_model().objects.create_user("09120000002", "test-password", is_staff=True)
        CafeMembership.objects.create(cafe=cls.north, user=cls.owner, role=CafeMembership.Role.OWNER)

    def setUp(self):
        cache.clear()

    def test_storefront_and_legacy_menu_are_scoped(self):
        prefix = "/api/cafes/north/menu"
        response = self.client.get(reverse("cafes:branding", args=["north"]))
        self.assertEqual(response.json()["primary_color"], "#56382D")
        self.assertEqual(response.json()["name"], "North")
        for part, item_id in (("items", self.north_item.pk), ("categories", self.north_category.pk)):
            response = self.client.get(f"{prefix}/{part}/")
            self.assertEqual(response.status_code, 200)
            self.assertEqual([record["id"] for record in response.json()["results"]], [item_id])
        self.assertEqual(self.client.get(f"{prefix}/items/{self.south_item.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"{prefix}/items/?category={self.south_category.pk}").status_code, 400)
        self.assertEqual(self.client.get("/api/menu/items/").json()["results"], [])
        self.assertEqual(self.client.get("/api/cafes/unknown/menu/items/").status_code, 404)

    def test_membership_controls_writes_even_for_non_platform_staff(self):
        north = reverse("cafes:branding", args=["north"])
        south = reverse("cafes:branding", args=["south"])
        self.client.force_login(self.owner)
        response = self.client.patch(north, {"primary_color": "#112233"}, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["primary_color"], "#112233")
        self.assertEqual(
            self.client.patch(north, {"accent_color": "orange"}, content_type="application/json").status_code, 400,
        )
        self.assertEqual(
            self.client.patch(south, {"name": "Other"}, content_type="application/json").status_code, 403,
        )
        self.assertEqual(
            self.client.patch(f"/api/cafes/north/menu/items/{self.south_item.pk}/",
                              {"name": "Other"}, content_type="application/json").status_code, 404,
        )
        response = self.client.patch(
            f"/api/cafes/north/menu/items/{self.north_item.pk}/",
            {"category": self.south_category.pk}, content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.north_item.refresh_from_db()
        self.assertEqual(self.north_item.category_id, self.north_category.pk)

        self.client.force_login(self.staff)
        self.assertEqual(
            self.client.patch(north, {"name": "Other"}, content_type="application/json").status_code, 403,
        )
        self.assertEqual(self.client.get(reverse("admin:cafes_cafe_changelist")).status_code, 403)

    def test_member_can_create_catalog_data_and_slug_is_unique_per_cafe(self):
        self.client.force_login(self.owner)
        prefix = "/api/cafes/north/menu"
        with TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            response = self.client.post(f"{prefix}/categories/", {
                "name": "Menu", "slug": "coffee", "icon": uploaded_image(),
            })
            self.assertEqual(response.status_code, 400)
            response = self.client.post(f"{prefix}/categories/", {
                "name": "Pastries", "slug": "pastries", "icon": uploaded_image(),
            })
            self.assertEqual(response.status_code, 201, response.json())
            category = Category.objects.get(pk=response.json()["id"])
            self.assertEqual(category.cafe_id, self.north.pk)
            self.assertTrue(category.icon.name.startswith(f"cafes/{self.north.pk}/"))
            response = self.client.post(f"{prefix}/items/", {
                "name": "Cake", "description": "Fresh cake", "price": "40", "category": category.pk,
                "image": uploaded_image(),
            })
            self.assertEqual(response.status_code, 201, response.json())
            item = MenuItem.objects.get(pk=response.json()["id"])
            self.assertTrue(item.image.name.startswith(f"cafes/{self.north.pk}/"))

    def test_manual_renewal_reopens_the_storefront(self):
        url = reverse("cafes:branding", args=["north"])
        self.north.subscription_expires_at = timezone.now() - timedelta(seconds=1)
        self.north.save(update_fields=["subscription_expires_at"])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get("/api/cafes/north/menu/items/").status_code, 404)
        operator = get_user_model().objects.create_superuser(
            "09120000004", email="operator@example.test", password="test-password",
        )
        self.client.force_login(operator)
        local_expiry = timezone.localtime(self.expiry)
        response = self.client.post(reverse("admin:cafes_cafe_change", args=[self.north.pk]), {
            "name": self.north.name,
            "is_active": "on",
            "primary_color": self.north.primary_color,
            "accent_color": self.north.accent_color,
            "background_color": self.north.background_color,
            "font": self.north.font,
            "subscription_expires_at_0": local_expiry.strftime("%Y-%m-%d"),
            "subscription_expires_at_1": local_expiry.strftime("%H:%M:%S"),
            "_save": "Save",
        })
        self.assertEqual(response.status_code, 302)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 200)
        self.north.is_active = False
        self.north.save(update_fields=["is_active"])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_legacy_order_rejects_items_from_a_new_cafe(self):
        response = self.client.post("/api/orders/orders/", {
            "guest_phone": "09120000003",
            "delivery_method": "pickup",
            "items": [{"menu_item_id": self.north_item.pk, "quantity": 1}],
        }, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("items", response.json())
        self.assertFalse(Order.objects.exists())
