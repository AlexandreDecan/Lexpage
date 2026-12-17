import re

from django.contrib.auth.models import User
from django.db import models
from django.urls import reverse
from helpers.mentions import find_mentioned_users


class Message(models.Model):  # noqa: DJ008 -- Preserve the existing default model string representation.
    user = models.ForeignKey(User, related_name="+", on_delete=models.CASCADE)
    text = models.CharField(max_length=180, verbose_name="Message")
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
