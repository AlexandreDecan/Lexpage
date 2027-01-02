import datetime
import os
from pathlib import Path

from django.urls import reverse_lazy

BASE_DIR = Path(__file__).resolve().parent


# General
SITE_ID = 1
INTERNAL_IPS = ("127.0.0.1",)
ALLOWED_HOSTS = ["127.0.0.1"]
ANALYTICS = False
SITE_SCHEME = "http"
SITE_DOMAIN = ALLOWED_HOSTS[0]
SITE_NAME = "Roxpage"
SITE_DEMONYM = "Roxpagiens"
SITE_BIRTHDATE = datetime.date(1996, 4, 21)

# Configuration
WSGI_APPLICATION = "wsgi.application"
ROOT_URLCONF = "urls"
TEST_RUNNER = "django.test.runner.DiscoverRunner"
FIXTURE_DIRS = (BASE_DIR / "fixtures",)
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"
# A URL entered without a scheme starts with https://. This is the default since Django 6, which removes this setting.
FORMS_URLFIELD_ASSUME_HTTPS = True

INSTALLED_APPS = (
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.sites",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.admin",
    "django.contrib.humanize",
    "django.contrib.flatpages",
    "django.contrib.postgres",
    "rest_framework",
    "django_recaptcha",
    "widget_tweaks",
    "commons",
    "profile.apps.Config",
    "slogan.apps.Config",
    "minichat.apps.Config",
    "blog.apps.Config",
    "messaging.apps.Config",
    "board.apps.Config",
    "notifications.apps.Config",
    "events.apps.Config",
)

MIDDLEWARE = (
    "django.middleware.common.CommonMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "commons.last_visit_middleware.SetLastVisitMiddleware",
)


# Database & cache: PostgreSQL and Redis, from POSTGRES_* and REDIS_LOCATION. The defaults match compose.yaml
# (development); settings_production and settings_dev complete DATABASES without modifying this dictionary.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "appdb"),
        "USER": os.environ.get("POSTGRES_USER", "postgres"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
        "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
    }
}
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": f"redis://{os.environ.get('REDIS_LOCATION', '127.0.0.1:6379')}",
    }
}


# Static files
MEDIA_ROOT = BASE_DIR / "media_pub"
MEDIA_URL = "/media/"
STATIC_ROOT = BASE_DIR / "static_pub"
STATIC_URL = "/static/"
STATICFILES_FINDERS = (
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
    # 'django.contrib.staticfiles.finders.DefaultStorageFinder',
)
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage",
    },
}

# Templates
TEMPLATES = [  # https://docs.djangoproject.com/en/1.9/ref/templates/upgrading/#the-templates-settings
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "commons.context_processors.online_settings",
                "commons.context_processors.global_settings",
                "django.contrib.auth.context_processors.auth",
                "django.template.context_processors.request",
                "django.template.context_processors.debug",
                "django.template.context_processors.i18n",
                "django.template.context_processors.media",
                "django.template.context_processors.static",
                "django.template.context_processors.tz",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]


# Date & time
TIME_ZONE = "Europe/Brussels"
LANGUAGE_CODE = "fr"
USE_I18N = True
USE_TZ = False

DATE_FORMAT = "j F Y"
SHORT_DATE_FORMAT = "d/m/y"
TIME_FORMAT = "H\\hi"
DATETIME_FORMAT = DATE_FORMAT + " " + TIME_FORMAT
SHORT_DATETIME_FORMAT = SHORT_DATE_FORMAT + " " + TIME_FORMAT


# Authentification & session
AUTHENTICATION_BACKENDS = ("profile.backend.CaseInsensitiveModelBackend",)

ACCOUNT_ACTIVATION_DAYS = 5
LOGIN_REDIRECT_URL = "homepage"
LOGIN_URL = "auth_login"
LOGOUT_URL = "auth_logout"

REST_FRAMEWORK = {
    # Use Django's standard `django.contrib.auth` permissions,
    # or allow read-only access for unauthenticated users.
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.DjangoModelPermissionsOrAnonReadOnly"]
}

SESSION_EXPIRE_AT_BROWSER_CLOSE = False
USER_IS_ONLINE_TIMEOUT = 5  # in minutes
SESSION_SERIALIZER = "django.contrib.sessions.serializers.JSONSerializer"
SESSION_COOKIE_AGE = 7257600  # 3 months

ABSOLUTE_URL_OVERRIDES = {
    "auth.user": lambda u: reverse_lazy("profile_show", kwargs={"username": u.username}),
}


# Recaptcha
RECAPTCHA_PUBLIC_KEY = "6LdAH_ASAAAAACAHEysPBjLekWJX94nYM0hI3hHy"


# Smileys
EMOTICONS_AS_EMOJIS = False  # Display ":-)" and the like as Unicode emojis, instead of the smileys of the site


# Minichat
MINICHAT_LATEST_MESSAGES = 30  # Number of messages in the sidebar, the other ones are in the archives


# Events
# What the block "Événements" displays
BIRTHDAYS_ENABLED = True  # Birthdays of the site and of the members
REGISTRATION_ANNIVERSARIES_ENABLED = True  # Registration anniversaries of the members, every 5 years
ALMANAC_ENABLED = True  # Feasts, seasons, world days... stored in the database


# Themes
THEMES = {
    "ALL": (
        ("style", "Lexpage"),
        ("style_nowel", "Nowel"),
        ("style_st_patrick", "Saint-Patrick"),
        ("style_halloween", "Halloween"),
        ("style_valentin", "Saint-Valentin"),
        ("style_festive", "Lexpage festif"),
    ),
    "DEFAULT": "style",
    # Themes replacing DEFAULT every year: (theme, first day, last day), as inclusive (month, day)
    # in the same year.
    "SEASONAL": (
        ("style_festive", (1, 1), (1, 2)),
        ("style_valentin", (2, 14), (2, 14)),
        ("style_st_patrick", (3, 17), (3, 17)),
        ("style_festive", (SITE_BIRTHDATE.month, SITE_BIRTHDATE.day), (SITE_BIRTHDATE.month, SITE_BIRTHDATE.day)),
        ("style_halloween", (10, 30), (11, 1)),
        ("style_nowel", (12, 23), (12, 25)),
    ),
    "FORCED": None,
}
