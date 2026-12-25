import json
import os
import subprocess
import sys

from django.conf import settings
from django.test import SimpleTestCase


class ProductionSecuritySettingsTests(SimpleTestCase):
    """Production defaults must enable HTTPS enforcement and HSTS."""

    def test_https_redirect_and_hsts_are_enabled_outside_debug(self):
        env = os.environ.copy()
        env["DEBUG"] = "False"
        env["DJANGO_SETTINGS_MODULE"] = "config.settings"

        # Test production defaults, not environment overrides.
        env.pop("SECURE_SSL_REDIRECT", None)
        env.pop("SECURE_HSTS_SECONDS", None)

        script = """
        import os
        import json
        import django

        os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
        django.setup()

        from django.conf import settings

        print(json.dumps({
            "debug": settings.DEBUG,
            "ssl_redirect": settings.SECURE_SSL_REDIRECT,
            "hsts_seconds": settings.SECURE_HSTS_SECONDS,
        }))
        """

        result = subprocess.run(
            [sys.executable, "-c", script],
            cwd=settings.BASE_DIR,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )

        output = result.stdout.strip().splitlines()[-1]
        production_settings = json.loads(output)

        self.assertFalse(production_settings["debug"])
        self.assertTrue(production_settings["ssl_redirect"])
        self.assertGreaterEqual(
            production_settings["hsts_seconds"],
            31536000,
        )

    def test_api_throttling_has_anonymous_and_authenticated_limits(self):
        throttle_classes = settings.REST_FRAMEWORK['DEFAULT_THROTTLE_CLASSES']
        throttle_rates = settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']

        self.assertIn('rest_framework.throttling.AnonRateThrottle', throttle_classes)
        self.assertIn('rest_framework.throttling.UserRateThrottle', throttle_classes)
        self.assertIn('anon', throttle_rates)
        self.assertIn('user', throttle_rates)
