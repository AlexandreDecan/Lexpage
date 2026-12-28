import datetime

from django.conf import settings
from django.contrib.auth.models import User
from django.core import signing
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.utils.crypto import constant_time_compare, salted_hmac

from commons.context_processors import global_settings

SALT = "profile.email_change"
EXPIRATION_DAYS = 3


def _state(user):
    """
    Return a digest that changes with the email address or the password of the user, so that a link can be used only
    once, and is no longer valid after a password change.
    """
    return salted_hmac(SALT, f"{user.password}{user.email}", algorithm="sha256").hexdigest()


def make_token(user, email):
    return signing.dumps({"user": user.pk, "email": email, "state": _state(user)}, salt=SALT)


def read_token(token):
    """
    Return the user and the new email address of a token, or None if it is invalid, expired or already used.
    """
    try:
        data = signing.loads(token, salt=SALT, max_age=datetime.timedelta(days=EXPIRATION_DAYS))
        user = User.objects.get(pk=data["user"], is_active=True)
    except signing.BadSignature, User.DoesNotExist:
        return None
    if not constant_time_compare(data["state"], _state(user)):
        return None
    return user, data["email"]


def is_email_available(user, email):
    return not User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists()


def send_confirmation_email(user, email):
    """
    Send the confirmation link to the new address. The address of the user is unchanged until it is confirmed.
    """
    context = {
        "user": user,
        "token": make_token(user, email),
        "expiration_days": EXPIRATION_DAYS,
        **global_settings(),
    }
    subject = "".join(render_to_string("profile/email_change_subject.txt", context).splitlines())
    message = render_to_string("profile/email_change_email.txt", context)
    send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [email])
