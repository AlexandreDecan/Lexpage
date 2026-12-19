"""
Production settings, entirely driven by the environment. This module contains no secret.

Required variables: DJANGO_SECRET_KEY, DJANGO_ALLOWED_HOSTS (comma-separated),
DJANGO_CSRF_TRUSTED_ORIGINS (comma-separated, with scheme, e.g. https://example.org),
RECAPTCHA_PUBLIC_KEY and RECAPTCHA_PRIVATE_KEY.
See deploy/docs/DEPLOIEMENT.md for the complete list.

Note: settings_prod.py (ignored by Git) may still be used locally on the current server.
"""

import os

from django.core.exceptions import ImproperlyConfigured
from settings_common import *


def _required(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise ImproperlyConfigured(f"The environment variable {name} is required by settings_production.")
    return value


def _required_list(name):
    values = [item.strip() for item in _required(name).split(",") if item.strip()]
    if not values:
        raise ImproperlyConfigured(f"The environment variable {name} must contain at least one value.")
    return values


def _bool(name, default=False):
    value = os.environ.get(name)
    if value is None or not value.strip():
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _admins(value):
    # Format: "Name <address>,Other Name <address>" (a bare address is accepted too).
    admins = []
    for item in value.split(","):
        item = item.strip()
        if not item:
            continue
        if "<" in item and item.endswith(">"):
            name, _, address = item[:-1].partition("<")
            admins.append((name.strip() or address.strip(), address.strip()))
        else:
            admins.append((item, item))
    return admins


# General
DEBUG = False
SECRET_KEY = _required("DJANGO_SECRET_KEY")
ALLOWED_HOSTS = _required_list("DJANGO_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = _required_list("DJANGO_CSRF_TRUSTED_ORIGINS")

SITE_SCHEME = "https"
SITE_DOMAIN = os.environ.get("SITE_DOMAIN") or ALLOWED_HOSTS[0]
ANALYTICS = _bool("ANALYTICS")


# Database & cache: those of settings_common (POSTGRES_* and REDIS_LOCATION), with persistent connections.
DATABASES = {
    "default": {
        **DATABASES["default"],
        "CONN_MAX_AGE": int(os.environ.get("DJANGO_CONN_MAX_AGE", "60")),
        "CONN_HEALTH_CHECKS": True,
    }
}


# Email & admin
ADMINS = _admins(os.environ.get("DJANGO_ADMINS", ""))
MANAGERS = ADMINS
if os.environ.get("DJANGO_SERVER_EMAIL"):
    SERVER_EMAIL = os.environ["DJANGO_SERVER_EMAIL"]
if os.environ.get("DJANGO_DEFAULT_FROM_EMAIL"):
    DEFAULT_FROM_EMAIL = os.environ["DJANGO_DEFAULT_FROM_EMAIL"]
if os.environ.get("EMAIL_HOST"):
    EMAIL_HOST = os.environ["EMAIL_HOST"]
    EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "25"))
    EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
    # STARTTLS (usually port 587) and implicit TLS (usually port 465) are mutually exclusive.
    EMAIL_USE_TLS = _bool("EMAIL_USE_TLS")
    EMAIL_USE_SSL = _bool("EMAIL_USE_SSL")
    if EMAIL_USE_TLS and EMAIL_USE_SSL:
        raise ImproperlyConfigured("EMAIL_USE_TLS and EMAIL_USE_SSL are mutually exclusive: enable only one of them.")


# Recaptcha: both keys are required, without fallback to the (old) public key of settings_common, so that a
# forgotten variable can never silently produce a public/private key mismatch.
RECAPTCHA_PUBLIC_KEY = _required("RECAPTCHA_PUBLIC_KEY")
RECAPTCHA_PRIVATE_KEY = _required("RECAPTCHA_PRIVATE_KEY")


# Security
# settings_common does not enable SecurityMiddleware, without which the SECURE_* settings below
# (nosniff, HSTS) have no effect.
MIDDLEWARE = ("django.middleware.security.SecurityMiddleware", *MIDDLEWARE)
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_CONTENT_TYPE_NOSNIFF = True
if _bool("DJANGO_SECURE_PROXY_SSL_HEADER", default=True):
    # Enabled by default: the documented deployment is always behind a reverse proxy (nginx) that terminates HTTPS and
    # overwrites X-Forwarded-Proto (deploy/docs/DEPLOIEMENT.md), and gunicorn only listens on 127.0.0.1. Without this
    # setting, Django believes every request is plain HTTP and builds http:// links. Set the variable to false when
    # no such proxy is in front; it must never be enabled if clients can reach gunicorn directly.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# Increase progressively (e.g. 300, 86400, then 31536000) once HTTPS is known to work everywhere.
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_SECURE_HSTS_SECONDS", "0"))


# Logging: console (one line per record, suited to containers: stdout/stderr) plus an e-mail to ADMINS for each
# server error (HTTP 500). Redefining the "django" logger replaces Django's default configuration, which is the one
# that sends these e-mails: the mail_admins handler is therefore declared again, on "django.request" (which
# propagates to "django", hence to the console as well).
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "require_debug_false": {"()": "django.utils.log.RequireDebugFalse"},
    },
    "formatters": {
        "container": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "container"},
        "mail_admins": {
            "class": "django.utils.log.AdminEmailHandler",
            "level": "ERROR",
            "filters": ["require_debug_false"],
        },
    },
    "root": {"handlers": ["console"], "level": os.environ.get("DJANGO_LOG_LEVEL", "WARNING")},
    "loggers": {
        "django": {"handlers": ["console"], "level": os.environ.get("DJANGO_LOG_LEVEL", "INFO"), "propagate": False},
        "django.request": {"handlers": ["mail_admins"], "level": "ERROR", "propagate": True},
    },
}
