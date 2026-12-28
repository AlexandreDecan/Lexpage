from django import forms
from django.urls import reverse_lazy

from profile.models import ActiveUser

from .models import Message


class ReplyForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["text"].widget.attrs.update({"rows": 5})

    class Meta:
        model = Message
        fields = ("text",)


class NewThreadForm(forms.Form):
    MAX_RECIPIENTS = 9

    title = forms.CharField(
        max_length=60,
        required=False,
        label="Sujet de la conversation",
        help_text="Si vous laissez ce champ vide, il sera complété automatiquement.",
    )
    recipients = forms.CharField(
        max_length=100,
        label="Destinataires",
        help_text=f"Vous pouvez choisir jusqu'à {MAX_RECIPIENTS} destinataires, séparés par un espace.",
    )
    text = forms.CharField(label="Message", required=True, widget=forms.Textarea({"rows": 5}))

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user")
        super().__init__(*args, **kwargs)
        self.fields["recipients"].widget.attrs.update(
            {"data-suggest-url": reverse_lazy("profile_api_list"), "data-suggest-multiple": True}
        )

    def clean_recipients(self):
        recipients = []
        for username in set(self.cleaned_data["recipients"].split()):  # Handle duplicates
            try:
                user = ActiveUser.objects.get(username=username)
            except ActiveUser.DoesNotExist as error:
                raise forms.ValidationError(f"Le nom d'utilisateur {username} est incorrect.") from error
            if user.get_username() == self.user.get_username():
                raise forms.ValidationError("Vous ne devez pas vous inscrire dans les destinataires.")
            recipients.append(user)

        # OK, so we now have a list of User objects...
        if not recipients:
            raise forms.ValidationError("Vous devez au moins choisir un destinataire.")
        if len(recipients) > NewThreadForm.MAX_RECIPIENTS:
            raise forms.ValidationError(
                f"Vous ne pouvez entrer qu'au maximum {NewThreadForm.MAX_RECIPIENTS} destinataires."
            )
        return recipients
