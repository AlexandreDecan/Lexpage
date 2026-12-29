from uuid import uuid4

from django.core.cache import cache
from rest_framework import status
from rest_framework.fields import BooleanField, CharField
from rest_framework.generics import DestroyAPIView, GenericAPIView, ListAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.serializers import ModelSerializer

from .models import Notification


class NotificationSerializer(ModelSerializer):
    """A serializer for the Notifications"""

    is_read = BooleanField()
    show_url = CharField()
    mark_url = CharField()
    dismiss_url = CharField()

    class Meta:
        model = Notification
        fields = ("id", "title", "description", "date", "icon", "is_read", "show_url", "mark_url", "dismiss_url")


class OwnNotificationsMixin:
    """Restrict the view to the notifications of the current user."""

    serializer_class = NotificationSerializer
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        return Notification.objects.filter(recipient=self.request.user)


class NotificationApiView(OwnNotificationsMixin, DestroyAPIView):
    def destroy(self, request, *args, **kwargs):
        response = super().destroy(request, *args, **kwargs)
        if response.status_code == 204:
            # Because of an old stupid bug in Firefox
            response.data = "1"
        return response


class NotificationMarkApiView(OwnNotificationsMixin, GenericAPIView):
    """Mark a notification as read or as unread."""

    read = True

    def post(self, request, *args, **kwargs):
        notification = self.get_object()
        if self.read:
            notification.mark_read()
        else:
            notification.mark_unread()
        return Response(self.get_serializer(notification).data)


class NotificationsListApiView(OwnNotificationsMixin, ListAPIView):
    def get_queryset(self):
        return super().get_queryset().order_by("-date")

    def list(self, request, *args, **kwargs):
        cached_hash = cache.get_or_set(f"cache-notifications-{request.user.username}", lambda: uuid4().hex, 60)
        if request.query_params.get("hash") == cached_hash:
            # Manually set the response with content to prevent a bug in Firefox
            response = Response("1", content_type="text/html", status=status.HTTP_304_NOT_MODIFIED)
        else:
            response = super().list(request, *args, **kwargs)
            response.data = {"results": response.data, "hash": cached_hash}
        return response
