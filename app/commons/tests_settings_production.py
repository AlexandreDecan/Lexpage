import copy
import importlib
import logging
import os
import subprocess
import sys
from unittest import mock

from django.conf import settings
from django.core import mail
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponse
from django.test import SimpleTestCase, override_settings
from django.urls import path
from django.utils.log import configure_logging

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
    """
    Import a fresh copy of settings_production with exactly the given environment. settings_common reads the
    environment too (database and cache): it is imported again as well, then the original module is put back.
    """
    common = sys.modules.get("settings_common")
    with mock.patch.dict(os.environ, env, clear=True):
        sys.modules.pop("settings_production", None)
        sys.modules.pop("settings_common", None)
        try:
            return importlib.import_module("settings_production")
        finally:
            sys.modules.pop("settings_production", None)
            sys.modules.pop("settings_common", None)
            if common is not None:
                sys.modules["settings_common"] = common


def boom(request):
    raise RuntimeError("boom (test d'une erreur 500)")


def fine(request):
    return HttpResponse("ok")


urlpatterns = [path("boom/", boom), path("fine/", fine)]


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

    def test_proxy_ssl_header_is_enabled_by_default(self):
        # Le déploiement documenté est toujours derrière nginx, qui écrase X-Forwarded-Proto.
        expected = ("HTTP_X_FORWARDED_PROTO", "https")
        self.assertEqual(load_settings_production(FAKE_ENV).SECURE_PROXY_SSL_HEADER, expected)
        self.assertEqual(
            load_settings_production({**FAKE_ENV, "DJANGO_SECURE_PROXY_SSL_HEADER": ""}).SECURE_PROXY_SSL_HEADER,
            expected,
        )
        self.assertEqual(
            load_settings_production({**FAKE_ENV, "DJANGO_SECURE_PROXY_SSL_HEADER": "true"}).SECURE_PROXY_SSL_HEADER,
            expected,
        )

    def test_proxy_ssl_header_can_be_disabled(self):
        for value in ("false", "0", "no", "off"):
            with self.subTest(value=value):
                module = load_settings_production({**FAKE_ENV, "DJANGO_SECURE_PROXY_SSL_HEADER": value})
                self.assertFalse(hasattr(module, "SECURE_PROXY_SSL_HEADER"))

    def test_https_links_behind_the_proxy(self):
        # Avec l'en-tête du proxy, Django construit des adresses https:// ; sans lui, il croit être en http://.
        module = load_settings_production(FAKE_ENV)
        with override_settings(
            ROOT_URLCONF=__name__,
            SECURE_PROXY_SSL_HEADER=module.SECURE_PROXY_SSL_HEADER,
            ALLOWED_HOSTS=["example.test"],
        ):
            behind_proxy = self.client_class(HTTP_X_FORWARDED_PROTO="https", HTTP_HOST="example.test")
            request = behind_proxy.get("/fine/").wsgi_request
            self.assertTrue(request.is_secure())
            self.assertEqual(request.build_absolute_uri("/x/"), "https://example.test/x/")

    def test_missing_required_variable(self):
        for name in (
            "DJANGO_SECRET_KEY",
            "DJANGO_ALLOWED_HOSTS",
            "DJANGO_CSRF_TRUSTED_ORIGINS",
            "RECAPTCHA_PUBLIC_KEY",
            "RECAPTCHA_PRIVATE_KEY",
        ):
            with self.subTest(name=name):
                env = {key: value for key, value in FAKE_ENV.items() if key != name}
                with self.assertRaisesMessage(ImproperlyConfigured, name):
                    load_settings_production(env)

    def test_recaptcha_keys_come_from_the_environment_only(self):
        module = load_settings_production(FAKE_ENV)
        self.assertEqual(module.RECAPTCHA_PUBLIC_KEY, "fake-public")
        self.assertEqual(module.RECAPTCHA_PRIVATE_KEY, "fake-private")
        # Pas de repli sur la clé publique de settings_common : une clé vide est refusée.
        with self.assertRaisesMessage(ImproperlyConfigured, "RECAPTCHA_PUBLIC_KEY"):
            load_settings_production({**FAKE_ENV, "RECAPTCHA_PUBLIC_KEY": "  "})

    def test_email_tls_and_ssl(self):
        smtp = {**FAKE_ENV, "EMAIL_HOST": "smtp.example.test", "EMAIL_HOST_USER": "mailer"}
        module = load_settings_production({**smtp, "EMAIL_PORT": "587", "EMAIL_USE_TLS": "true"})
        self.assertEqual((module.EMAIL_HOST, module.EMAIL_PORT), ("smtp.example.test", 587))
        self.assertTrue(module.EMAIL_USE_TLS)
        self.assertFalse(module.EMAIL_USE_SSL)
        module = load_settings_production({**smtp, "EMAIL_PORT": "465", "EMAIL_USE_SSL": "true"})
        self.assertEqual(module.EMAIL_PORT, 465)
        self.assertTrue(module.EMAIL_USE_SSL)
        self.assertFalse(module.EMAIL_USE_TLS)
        module = load_settings_production(smtp)
        self.assertFalse(module.EMAIL_USE_SSL)
        self.assertFalse(module.EMAIL_USE_TLS)
        with self.assertRaisesMessage(ImproperlyConfigured, "mutually exclusive"):
            load_settings_production({**smtp, "EMAIL_USE_TLS": "true", "EMAIL_USE_SSL": "true"})

    def test_empty_required_variable(self):
        with self.assertRaises(ImproperlyConfigured):
            load_settings_production({**FAKE_ENV, "DJANGO_ALLOWED_HOSTS": " , "})

    def test_check_deploy_has_no_error(self):
        manage_py = os.path.join(settings.BASE_DIR, "manage.py")
        env = {
            **FAKE_ENV,
            "PATH": os.environ.get("PATH", ""),
            "DJANGO_SETTINGS_MODULE": "settings_production",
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


class LoggingTests(SimpleTestCase):
    def test_django_request_logger_mails_admins(self):
        module = load_settings_production(FAKE_ENV)
        handler = module.LOGGING["handlers"]["mail_admins"]
        self.assertEqual(handler["class"], "django.utils.log.AdminEmailHandler")
        self.assertEqual(handler["level"], "ERROR")
        self.assertEqual(handler["filters"], ["require_debug_false"])
        self.assertIn("require_debug_false", module.LOGGING["filters"])
        request_logger = module.LOGGING["loggers"]["django.request"]
        self.assertIn("mail_admins", request_logger["handlers"])
        self.assertEqual(request_logger["level"], "ERROR")
        # La propagation vers le logger « django » (console) est conservée.
        self.assertTrue(request_logger["propagate"])
        self.assertEqual(module.LOGGING["loggers"]["django"]["handlers"], ["console"])

    def test_server_error_sends_mail_to_admins(self):
        module = load_settings_production({**FAKE_ENV, "DJANGO_ADMINS": "Admin <admin@example.test>"})
        config = copy.deepcopy(module.LOGGING)
        config["handlers"]["console"] = {"class": "logging.NullHandler"}  # pas de trace dans la sortie des tests
        try:
            configure_logging("logging.config.dictConfig", config)
            with override_settings(ROOT_URLCONF=__name__, ADMINS=module.ADMINS, DEBUG=False):
                response = self.client_class(raise_request_exception=False).get("/boom/")
                self.assertEqual(response.status_code, 500)
                self.assertEqual(len(mail.outbox), 1)
                self.assertEqual(mail.outbox[0].to, ["admin@example.test"])
                self.assertIn("Internal Server Error: /boom/", mail.outbox[0].subject)
                # Une page qui fonctionne n'envoie rien.
                mail.outbox.clear()
                self.assertEqual(self.client_class().get("/fine/").status_code, 200)
                self.assertEqual(mail.outbox, [])
        finally:
            # Retour à la configuration des réglages de test (le logger django.request garde ses gestionnaires).
            logging.getLogger("django.request").handlers.clear()
            configure_logging(settings.LOGGING_CONFIG, settings.LOGGING)
