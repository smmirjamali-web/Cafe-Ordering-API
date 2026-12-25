from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from .models import Category, MenuItem


class MenuQueriesTests(TestCase):
    def setUp(self):
        cache.clear()
        for number in range(3):
            category = Category.objects.create(name=f"Category {number}", slug=f"category-{number}")
            MenuItem.objects.create(category=category, name=f"Drink {number}", price=100)

    def test_menu_items_join_category_in_a_single_query(self):
        with self.assertNumQueries(2):
            response = self.client.get(reverse("menu-item-list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["results"]), 3)

    def test_category_counts_use_one_aggregate_query(self):
        with self.assertNumQueries(2):
            response = self.client.get(reverse("category-list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["items_count"] for item in response.json()["results"]], [1, 1, 1])
