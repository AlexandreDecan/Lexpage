import re

from django.contrib.auth.models import User
from django.db import models
from django.urls import reverse
from helpers.mentions import find_mentioned_users

# Maximal length of a message, as stored in the database
MESSAGE_MAX_LENGTH = 180

# Maximal length of a message submitted in the minichat. Longer messages than
# MESSAGE_MAX_LENGTH are automatically split into several messages.
INPUT_MAX_LENGTH = 300


def split_text(text, limit=MESSAGE_MAX_LENGTH):
    """
    Split given text into a list of parts whose length does not exceed given limit.
    Text is split on spaces (that are not kept). If a part cannot be split on a space,
    it is split at the limit.

    :param text: text to split
    :param limit: maximal length of each part
    :return: list of non-empty parts
    """
    parts = []
    text = text.strip(" ")
    while len(text) > limit:
        cut = text.rfind(" ", 0, limit + 1)
        if cut > 0:
            parts.append(text[:cut].rstrip(" "))
            text = text[cut + 1 :].lstrip(" ")
        else:
            parts.append(text[:limit])
            text = text[limit:].lstrip(" ")
    if text:
        parts.append(text)
    return parts


class Message(models.Model):  # noqa: DJ008 -- Preserve the existing default model string representation.
    user = models.ForeignKey(User, related_name="+", on_delete=models.CASCADE)
    text = models.CharField(max_length=MESSAGE_MAX_LENGTH, verbose_name="Message")
    date = models.DateTimeField(verbose_name="Heure", auto_now_add=True)

    class Meta:
        get_latest_by = "date"
        ordering = ["date"]

    def get_absolute_url(self):
        return reverse("minichat_archives", kwargs={"year": self.date.year, "month": self.date.month}) + f"#m{self.pk}"

    def parse_anchors(self):
        """
        Parse current message, look for @anchor, and return a list of
        valid user that are targeted by such anchors.
        :return: List of users
        """
        return list(find_mentioned_users(self.text))

    def substitute(self):
        """
        If message is, eg. 's/from/to', replace first occurrence of 'from' by
        'to' in the last message of this author. Old text is available using *old_tex* attribute.
        :return: Unsaved modified message, or None
        """
        match = re.match(r"s/(.+)/(.*)", self.text)
        if match:
            try:
                # Get latest message for this author
                message = Message.objects.filter(user=self.user).latest()
                message.old_text = message.text

                # Replace text
                message.text = message.text.replace(match.groups()[0], match.groups()[1], 1)
                return message
            except Message.DoesNotExist:
                return None
        return None
