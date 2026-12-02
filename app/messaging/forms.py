from profile.models import ActiveUser

from django import forms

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
        self.fields["recipients"].widget.attrs.update({"class": "username_complete"})

    def clean_recipients(self):
        recipients_raw = self.cleaned_data["recipients"]
        recipients = []

        for recipient in set(recipients_raw.split(" ")):  # Handle duplicates
            recipient = recipient.strip()
            try:
                if len(recipient) > 0:
                    user = ActiveUser.objects.all().get(username=recipient)
                    if user.get_username() == self.user.get_username():
                        raise forms.ValidationError("Vous ne devez pas vous inscrire dans les destinataires.")
                    else:
                        recipients.append(user)
            except ActiveUser.DoesNotExist as error:
                raise forms.ValidationError(f"Le nom d'utilisateur {recipient} est incorrect.") from error

        # OK, so we now have a list of User objects...
        if not (1 <= len(recipients)):
            raise forms.ValidationError("Vous devez au moins choisir un destinataire.")
        if not (len(recipients) <= NewThreadForm.MAX_RECIPIENTS):
            raise forms.ValidationError(
                f"Vous ne pouvez entrer qu'au maximum {NewThreadForm.MAX_RECIPIENTS} destinataires."
            )
        return recipients
