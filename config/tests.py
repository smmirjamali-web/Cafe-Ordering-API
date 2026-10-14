from django.conf import settings
from django.test import SimpleTestCase


class ProductionSecuritySettingsTests(SimpleTestCase):
    """Production defaults must enable HTTPS enforcement and HSTS."""

    def test_https_redirect_and_hsts_are_enabled_outside_debug(self):
        if settings.DEBUG:
            self.skipTest('Run with DEBUG=False to verify production defaults.')

        self.assertTrue(settings.SECURE_SSL_REDIRECT)
        self.assertGreaterEqual(settings.SECURE_HSTS_SECONDS, 31536000)

    def test_api_throttling_has_anonymous_and_authenticated_limits(self):
        throttle_classes = settings.REST_FRAMEWORK['DEFAULT_THROTTLE_CLASSES']
        throttle_rates = settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']

        self.assertIn('rest_framework.throttling.AnonRateThrottle', throttle_classes)
        self.assertIn('rest_framework.throttling.UserRateThrottle', throttle_classes)
        self.assertIn('anon', throttle_rates)
        self.assertIn('user', throttle_rates)
