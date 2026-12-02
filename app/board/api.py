from profile.api import UserSerializer

from rest_framework import mixins, serializers, viewsets

from .models import Message


class MessageSerializer(serializers.ModelSerializer):
    author = UserSerializer()

    class Meta:
        model = Message
        fields = (
            "author",
            "text",
            "date",
        )


class MessageViewSet(mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = MessageSerializer
    queryset = Message.objects
