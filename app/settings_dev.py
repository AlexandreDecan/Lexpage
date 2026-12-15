import os

from settings_common import *

# General
DEBUG = True
SECRET_KEY = "SecretKeyForDevelopmentEnvironment"
SITE_NAME = "Lexpage-devel"
SITE_DEMONYM = "Lexpagiens"


# Static: not minified, unless DJANGO_MINIFY is set (e.g. to run the Selenium tests on minified files).
MINIFY_JS = MINIFY_CSS = os.environ.get("DJANGO_MINIFY", "").strip().lower() in ("1", "true", "yes", "on")
# Development servers serve source files, so they cannot serve manifest-hashed URLs.
STORAGES = {
    **STORAGES,
    "staticfiles": {
        "BACKEND": "minify.MinifyStatic",
    },
}


# Database & cache: those of settings_common (PostgreSQL 19 and Redis from compose.yaml, scripts/dev.sh up, or
# elsewhere through POSTGRES_* and REDIS_LOCATION, e.g. CI services), with the password of compose.yaml by default.
DATABASES = {"default": {**DATABASES["default"], "PASSWORD": os.environ.get("POSTGRES_PASSWORD", "postgres")}}


# Email & admin
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = "admin.dev@fakemail.com"
ADMINS = (("AdminDev", "admin.dev@fakemail.com"),)
MANAGERS = ADMINS


# Recaptcha
RECAPTCHA_PUBLIC_KEY = "6LeIxAcTAAAAAJcZVRqyHh71UMIEGNQ_MXjiZKhI"
RECAPTCHA_PRIVATE_KEY = "6LeIxAcTAAAAAGG-vFI1TnRWxMZNFuojJ4WifJWe"
SILENCED_SYSTEM_CHECKS = ["django_recaptcha.recaptcha_test_key_error"]


# Logging
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
        },
    },
    "loggers": {
        "django": {
            "handlers": ["console"],
            "level": "INFO",
        },
    },
}


# Tests
SELENIUM_WEBDRIVER = os.environ.get("SELENIUM_WEBDRIVER", None)
