import os

from settings_common import *
from settings_env import cache_from_env, database_from_env

# General
DEBUG = True
SECRET_KEY = "SecretKeyForDevelopmentEnvironment"
SITE_NAME = "Lexpage-devel"
SITE_DEMONYM = "Lexpagiens"


# Static
MINIFY_JS = MINIFY_CSS = False
# Development servers serve source files, so they cannot serve manifest-hashed URLs.
STORAGES = {
    **STORAGES,
    "staticfiles": {
        "BACKEND": "minify.MinifyStatic",
    },
}


# Database & cache: PostgreSQL 19 and Redis, as in production, from compose.yaml (scripts/dev.sh up).
# The defaults match compose.yaml; POSTGRES_* and REDIS_LOCATION point elsewhere (CI services).
DATABASES = database_from_env()
DATABASES["default"]["PASSWORD"] = os.environ.get("POSTGRES_PASSWORD", "postgres")
CACHES = cache_from_env()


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
