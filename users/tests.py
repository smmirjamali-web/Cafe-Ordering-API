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

class AccountSecurityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def test_password_change_uses_dedicated_hashed_flow(self):
        from .models import CustomUser

        user = CustomUser.objects.create_user('09120000200', password='Before-example-432!')
        self.client.force_authenticate(user)
        profile = self.client.patch(reverse('custom-user-detail', args=[user.pk]), {
            'password': 'After-example-643!',
        }, format='json')
        self.assertEqual(profile.status_code, status.HTTP_400_BAD_REQUEST)
        user.refresh_from_db()
        self.assertTrue(user.check_password('Before-example-432!'))

        response = self.client.post(reverse('custom-user-change-password'), {
            'current_password': 'Before-example-432!',
            'new_password': 'After-example-643!',
        }, format='json')
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        user.refresh_from_db()
        self.assertNotEqual(user.password, 'After-example-643!')
        self.assertTrue(user.check_password('After-example-643!'))

    def test_public_phone_checks_have_same_response_for_existing_numbers(self):
        from .models import CustomUser

        CustomUser.objects.create_user('09120000201')
        url = reverse('custom-user-check-phone')
        existing = self.client.post(url, {'phone_number': '09120000201'}, format='json')
        new = self.client.post(url, {'phone_number': '09120000202'}, format='json')
        self.assertEqual(existing.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual((existing.status_code, existing.data), (new.status_code, new.data))

    def test_signup_requires_message_code_and_normalizes_phone(self):
        from django.test import override_settings

        from .models import CustomUser

        phone = '+98 912 000 0203'
        registration = reverse('custom-user-list')
        with override_settings(KAVEH_NEGAR_API_KEY='test', KAVEH_NEGAR_SENDER='test'):
            with patch('notifications.tasks.deliver_phone_challenge.apply_async') as send:
                response = self.client.post(reverse('custom-user-request-phone-verification'), {
                    'phone_number': phone,
                }, format='json')
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        target, code = send.call_args.kwargs['args']
        self.assertEqual(target, '09120000203')
        data = {'phone_number': phone, 'password': 'Signup-example-381!'}
        response = self.client.post(registration, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(CustomUser.objects.filter(phone_number=target).exists())
        response = self.client.post(registration, {**data, 'verification_code': code}, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(CustomUser.objects.get(phone_number=target).check_password(data['password']))


    def test_password_change_invalidates_refresh_token(self):
        from rest_framework_simplejwt.tokens import RefreshToken

        from .models import CustomUser

        user = CustomUser.objects.create_user('09120000204', password='Before-example-432!')
        refresh = str(RefreshToken.for_user(user))
        self.client.force_authenticate(user)
        changed = self.client.post(reverse('custom-user-change-password'), {
            'current_password': 'Before-example-432!',
            'new_password': 'After-example-643!',
        }, format='json')
        self.assertEqual(changed.status_code, status.HTTP_204_NO_CONTENT)
        self.client.force_authenticate(None)
        response = self.client.post(reverse('token_refresh'), {'refresh': refresh}, format='json')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
