from settings_common import *

SECRET_KEY = "collectstatic-build-only-secret-key"
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

# Neither secret nor reCAPTCHA key here: this module never serves a page (collectstatic, makemigrations --check).
SILENCED_SYSTEM_CHECKS = ["django_recaptcha.recaptcha_test_key_error"]
