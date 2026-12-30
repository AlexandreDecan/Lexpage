from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import BlogPost


@receiver(post_delete, sender=BlogPost)
def remove_pending_notifications_when_deleted(sender, instance, **kwargs):
    instance.pending_notifications().delete()
