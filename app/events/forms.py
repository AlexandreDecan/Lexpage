from django import forms

from .models import Event


class EventProposalForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = ("dates", "title", "source")
        widgets = {
            "dates": forms.TextInput(attrs={"placeholder": "Date (25/12)", "aria-label": "Date"}),
            "title": forms.TextInput(attrs={"placeholder": "Nom de l'événement", "aria-label": "Nom de l'événement"}),
            "source": forms.TextInput(attrs={"placeholder": "Source ou lien", "aria-label": "Source ou lien"}),
        }

    def __init__(self, *args, author, **kwargs):
        super().__init__(*args, **kwargs)
        self.author = author

    def clean_title(self):
        title = self.cleaned_data["title"]
        if Event.objects.filter(title__iexact=title).exists():
            raise forms.ValidationError("« %(title)s » existe déjà, ou a déjà été proposé.", params={"title": title})
        return title

    def clean_source(self):
        source = self.cleaned_data["source"]
        return f"Proposé par {self.author}" + (f" : {source}" if source else "")
