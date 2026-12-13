import importlib
import os
import subprocess
import sys
from unittest import mock

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

FAKE_ENV = {
    "DJANGO_SECRET_KEY": "fake-secret-key-only-used-in-tests-0123456789-abcdefghijklmnopqrstuvwxyz",
    "DJANGO_ALLOWED_HOSTS": "example.test, www.example.test",
    "DJANGO_CSRF_TRUSTED_ORIGINS": "https://example.test",
    "POSTGRES_HOST": "db.invalid",
    "REDIS_LOCATION": "redis.invalid:6379",
    "RECAPTCHA_PUBLIC_KEY": "fake-public",
    "RECAPTCHA_PRIVATE_KEY": "fake-private",
}


def load_settings_production(env):
    """Import a fresh copy of settings_production with exactly the given environment."""
    with mock.patch.dict(os.environ, env, clear=True):
        sys.modules.pop("settings_production", None)
        try:
            return importlib.import_module("settings_production")
        finally:
            sys.modules.pop("settings_production", None)


class SettingsProductionTests(SimpleTestCase):
    def test_values_from_environment(self):
        module = load_settings_production({**FAKE_ENV, "DJANGO_ADMINS": "Admin <admin@example.test>"})
        self.assertFalse(module.DEBUG)
        self.assertEqual(module.ALLOWED_HOSTS, ["example.test", "www.example.test"])
        self.assertEqual(module.CSRF_TRUSTED_ORIGINS, ["https://example.test"])
        self.assertEqual(module.SITE_SCHEME, "https")
        self.assertEqual(module.SITE_DOMAIN, "example.test")
        self.assertEqual(module.ADMINS, [("Admin", "admin@example.test")])
        self.assertEqual(module.DATABASES["default"]["HOST"], "db.invalid")
        self.assertTrue(module.DATABASES["default"]["CONN_HEALTH_CHECKS"])
        self.assertEqual(module.DATABASES["default"]["CONN_MAX_AGE"], 60)
        self.assertEqual(module.CACHES["default"]["LOCATION"], "redis://redis.invalid:6379")
        self.assertTrue(module.SESSION_COOKIE_SECURE)
        self.assertTrue(module.CSRF_COOKIE_SECURE)
        self.assertEqual(module.SECURE_HSTS_SECONDS, 0)
        self.assertFalse(hasattr(module, "SECURE_PROXY_SSL_HEADER"))

    def test_proxy_ssl_header_is_optional(self):
        module = load_settings_production({**FAKE_ENV, "DJANGO_SECURE_PROXY_SSL_HEADER": "true"})
        self.assertEqual(module.SECURE_PROXY_SSL_HEADER, ("HTTP_X_FORWARDED_PROTO", "https"))

    def test_missing_required_variable(self):
        for name in ("DJANGO_SECRET_KEY", "DJANGO_ALLOWED_HOSTS", "DJANGO_CSRF_TRUSTED_ORIGINS"):
            with self.subTest(name=name):
                env = {key: value for key, value in FAKE_ENV.items() if key != name}
                with self.assertRaisesMessage(ImproperlyConfigured, name):
                    load_settings_production(env)

    def test_empty_required_variable(self):
        with self.assertRaises(ImproperlyConfigured):
            load_settings_production({**FAKE_ENV, "DJANGO_ALLOWED_HOSTS": " , "})

    def test_check_deploy_has_no_error(self):
        manage_py = os.path.join(settings.BASE_DIR, "manage.py")
        env = {
            **FAKE_ENV,
            "PATH": os.environ.get("PATH", ""),
            "DJANGO_SETTINGS_MODULE": "settings_production",
            "DJANGO_SECURE_PROXY_SSL_HEADER": "true",
        }
        result = subprocess.run(
            [sys.executable, manage_py, "check", "--deploy", "--fail-level", "ERROR"],
            cwd=settings.BASE_DIR,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_makemigrations_is_clean_with_production_settings(self):
        # Les modèles ne doivent pas dépendre de réglages propres à la production (comme SITE_SCHEME).
        manage_py = os.path.join(settings.BASE_DIR, "manage.py")
        env = {**FAKE_ENV, "PATH": os.environ.get("PATH", ""), "DJANGO_SETTINGS_MODULE": "settings_production"}
        result = subprocess.run(
            [sys.executable, manage_py, "makemigrations", "--check", "--dry-run", "--skip-checks"],
            cwd=settings.BASE_DIR,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
