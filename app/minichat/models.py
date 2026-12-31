import re

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse

from helpers.mentions import find_mentioned_users


class Message(models.Model):
    # Maximal length of a submitted message
    MAX_LENGTH = 250

    user = models.ForeignKey(User, related_name="+", on_delete=models.CASCADE)
    text = models.TextField(verbose_name="Message")
    date = models.DateTimeField(verbose_name="Heure", auto_now_add=True)

    class Meta:
        get_latest_by = "date"
        ordering = ["date"]

    def __str__(self):
        return self.text

    def get_absolute_url(self):
        return reverse("minichat_archives", kwargs={"year": self.date.year, "month": self.date.month}) + f"#m{self.pk}"

    def clean(self):
        # Called before each save (see signals.py). The margin of 10% allows a substitution to lengthen a message.
        limit = self.MAX_LENGTH + self.MAX_LENGTH // 10
        if len(self.text) > limit:
            raise ValidationError({"text": f"Le message ne peut dépasser {limit} caractères."})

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
        if not match:
            return None

        # Get latest message for this author
        message = Message.objects.filter(user=self.user).order_by("date").last()
        if message is None:
            return None

        # Replace text
        message.old_text = message.text
        message.text = message.text.replace(match.group(1), match.group(2), 1)
        return message
