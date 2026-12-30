from django import forms
from django.urls import reverse_lazy

from .models import Message


def text_widget_attrs():
    """
    Attributes of the BBCode textarea of a message, with autocompletion of @username (see autocomplete.js).
    """
    return {
        "class": "markup-input markup-input-bbcode mention-input",
        "data-mention-url": reverse_lazy("profile_api_list"),
    }


class MessageForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["text"].widget.attrs.update(text_widget_attrs())

    class Meta:
        model = Message
        fields = ("text",)


class MessageModerateForm(forms.ModelForm):
    MODERATE_CHOICES = ((False, "Modifier le message"), (True, "Modérer le message"))
    moderated = forms.TypedChoiceField(
        required=True, label="Action", choices=MODERATE_CHOICES, coerce=lambda value: value == "True"
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["text"].widget.attrs.update(text_widget_attrs())

    class Meta:
        model = Message
        fields = ("text", "moderated")


class ThreadForm(forms.ModelForm):
    title = forms.CharField(max_length=80, required=True, label="Sujet de la discussion")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["text"].widget.attrs.update(text_widget_attrs())

    class Meta:
        model = Message
        fields = (
            "title",
            "text",
        )
