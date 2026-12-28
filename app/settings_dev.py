import os

from settings_common import *

# General
DEBUG = True
SECRET_KEY = "SecretKeyForDevelopmentEnvironment"
SITE_NAME = "Lexpage-devel"
SITE_DEMONYM = "Lexpagiens"


# Tests serve the source files, without collectstatic. With DJANGO_STATIC_MANIFEST=1, as in the CI, they use the
# collected files and the manifest, as in production: a reference to a missing static file is then an error.
STATIC_MANIFEST = os.environ.get("DJANGO_STATIC_MANIFEST", "") == "1"
if not STATIC_MANIFEST:
    STORAGES = {
        **STORAGES,
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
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
