from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from rest_framework import status
from rest_framework.test import APIClient
from rest_framework.throttling import AnonRateThrottle

from .models import GuestCustomer
from .views import GuestCustomerViewSet


class GuestEndpointThrottleTests(TestCase):
    """Public guest creation must respect DRF anonymous throttling."""

    def setUp(self):
        self.client = APIClient()
        cache.clear()

    def test_guest_creation_is_throttled_for_anonymous_clients(self):
        url = reverse('guest-customer-create-or-get')

        self.assertIn(
            AnonRateThrottle,
            GuestCustomerViewSet.throttle_classes,
        )

        with patch.object(
            AnonRateThrottle,
            'get_rate',
            return_value='1/min',
        ):
            first_response = self.client.post(
                url,
                {'phone_number': '09120000101', 'name': 'Guest'},
                format='json',
            )

            second_response = self.client.post(
                url,
                {'phone_number': '09120000102', 'name': 'Guest'},
                format='json',
            )

        self.assertEqual(
            first_response.status_code,
            status.HTTP_201_CREATED,
        )
        self.assertEqual(
            second_response.status_code,
            status.HTTP_429_TOO_MANY_REQUESTS,
        )
        self.assertEqual(GuestCustomer.objects.count(), 1)