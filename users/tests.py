from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from rest_framework import status
from rest_framework.test import APIClient

from .models import GuestCustomer


class GuestEndpointThrottleTests(TestCase):
    """Public guest creation must respect DRF anonymous throttling."""

    def setUp(self):
        self.client = APIClient()
        cache.clear()

    @override_settings(
        REST_FRAMEWORK={
            'DEFAULT_AUTHENTICATION_CLASSES': [
                'rest_framework_simplejwt.authentication.JWTAuthentication',
                'rest_framework.authentication.SessionAuthentication',
            ],
            'DEFAULT_PERMISSION_CLASSES': [
                'rest_framework.permissions.IsAuthenticatedOrReadOnly',
            ],
            'DEFAULT_THROTTLE_CLASSES': [
                'rest_framework.throttling.AnonRateThrottle',
            ],
            'DEFAULT_THROTTLE_RATES': {'anon': '1/min'},
        }
    )
    def test_guest_creation_is_throttled_for_anonymous_clients(self):
        url = reverse('guest-customer-create-or-get')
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

        self.assertEqual(first_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second_response.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertEqual(GuestCustomer.objects.count(), 1)
