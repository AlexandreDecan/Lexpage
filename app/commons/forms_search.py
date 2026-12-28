import datetime

from django import forms
from django.urls import reverse_lazy

from helpers.dates import today

from .search import SEARCH
from .widgets import DateInput


class SearchForm(forms.Form):
    query_text = forms.CharField(
        required=True,
        label="Texte à rechercher",
        help_text="Les termes doivent être séparés par un espace, et peuvent être groupés à l'aide de guillemets.",
    )
    target = forms.TypedChoiceField(
        coerce=int, label="Rechercher dans...", choices=[(i, v["title"]) for i, v in enumerate(SEARCH)]
    )
    author = forms.CharField(
        required=False,
        label="Filtrer par auteur",
        help_text="Laissez vide si vous ne souhaitez pas ce critère.",
        widget=forms.TextInput(attrs={"data-suggest-url": reverse_lazy("profile_api_list")}),
    )
    date_start = forms.DateField(
        required=False,
        label="Filtrer par date, début de la période",
        help_text="Laissez vide si vous ne souhaitez pas ce critère.",
        widget=DateInput(),
    )
    date_end = forms.DateField(
        required=False,
        label="Filtrer par date, fin de la période",
        help_text="Laissez vide si vous ne souhaitez pas ce critère.",
        widget=DateInput(),
    )

    def clean_date_start(self):
        return self.cleaned_data["date_start"] or datetime.date.min

    def clean_date_end(self):
        return self.cleaned_data["date_end"] or today() + datetime.timedelta(1)
