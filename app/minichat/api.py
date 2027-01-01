import datetime
from uuid import uuid4

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.timezone import now
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.fields import CharField
from rest_framework.generics import CreateAPIView, ListAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.serializers import ModelSerializer, ValidationError

from commons.templatetags.smiley import smiley
from minichat.templatetags.minichat import urlize3
from profile.api import UserSerializer

from .models import Message


class BadSubstituteException(APIException):
    status_code = 400
    default_detail = "Malformed substitute"


class MinichatTextField(CharField):
    def to_representation(self, value):
        return super().to_representation(smiley(urlize3(value)))


class MessageSerializer(ModelSerializer):
    """A serializer for the minichat messages with the enhanced user serializer that comes in the
    profile app, so we get the username and the avatar in the same request that the minichat
    messages."""

    user = UserSerializer()

    class Meta:
        model = Message
        fields = (
            "user",
            "text",
            "date",
        )

    def build_standard_field(self, field_name, model_field):
        field_class, field_kwargs = super().build_standard_field(field_name, model_field)
        if field_name == "text":
            return MinichatTextField, field_kwargs
        return field_class, field_kwargs


class PostedMessageSerializer(MessageSerializer):
    """A subclass of MessageSerializer that only contains the text field, because there is no need
    to be able to modify the other messages."""

    class Meta:
        model = Message
        fields = ("text",)

    def build_standard_field(self, field_name, model_field):
        field_class, field_kwargs = super().build_standard_field(field_name, model_field)
        if field_name == "text":
            field_kwargs["max_length"] = Message.MAX_LENGTH
        return field_class, field_kwargs


class MinichatLatestMessagesView(ListAPIView):
    serializer_class = MessageSerializer

    def get_queryset(self):
        return Message.objects.select_related("user__profile").order_by("-date")[: settings.MINICHAT_LATEST_MESSAGES]

    def list(self, request, *args, **kwargs):
        cached_hash = cache.get_or_set("cache-minichat", lambda: uuid4().hex, 60)
        if request.query_params.get("hash") == cached_hash:
            # Manually set the response with content to prevent a bug in Firefox
            response = Response("1", content_type="text/html", status=status.HTTP_304_NOT_MODIFIED)
        else:
            response = super().list(request, *args, **kwargs)
            response.data = {"results": response.data, "hash": cached_hash}
        return response


class MinichatMessagePostView(CreateAPIView):
    """
    Handle message submission.
    We need CreateAPIView because there is ONE method we do not overwrite: get_success_headers
    """

    permission_classes = (IsAuthenticated,)
    serializer_class = PostedMessageSerializer

    def post(self, request, *args, **kwargs):
        """Handles simple substitution and message posting"""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        message = Message(user=self.request.user, text=serializer.validated_data["text"])
        substitute = message.substitute()
        if substitute:
            if now() - substitute.date > datetime.timedelta(minutes=5):
                # Notice that ValidationError comes from rest_framework.serializers, not Django!
                raise ValidationError("Un message ne peut être modifié que dans les 5 minutes qui suivent sa création.")
            try:
                substitute.save()
            except DjangoValidationError as e:
                raise ValidationError(e.message_dict) from e
            headers = self.get_success_headers(serializer.data)
            data = serializer.data
            data["substituted"] = PostedMessageSerializer(substitute).data
            return Response(data, status=status.HTTP_200_OK, headers=headers)
        message.save()

        data = serializer.data
        data["anchors"] = [anchor.get_username() for anchor in message.parse_anchors()]
        headers = self.get_success_headers(serializer.data)
        return Response(data, status=status.HTTP_201_CREATED, headers=headers)
