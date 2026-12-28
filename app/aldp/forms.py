from django import forms

from .models import Season


class DateTimeInput(forms.DateTimeInput):
    """
    Native date and time picker of the browser, which always exchanges ISO 8601 dates.
    """

    input_type = "datetime-local"

    def __init__(self, attrs=None):
        super().__init__(attrs, format="%Y-%m-%dT%H:%M")


class SeasonForm(forms.ModelForm):
    class Meta:
        model = Season
        fields = ("title", "description", "round_count", "question_count", "round_days")
        widgets = {"description": forms.Textarea({"rows": 4})}


class QuestionsForm(forms.Form):
    """
    One text field for each question of a round.
    """

    max_length = None

    def __init__(self, *args, round, **kwargs):
        super().__init__(*args, **kwargs)
        self.questions = {f"question-{question.pk}": question for question in round.questions.all()}
        for name, question in self.questions.items():
            self.fields[name] = forms.CharField(label=question.text, max_length=self.max_length, required=False)

    def question_fields(self):
        return [self[name] for name in self.questions]

    def texts(self):
        """
        Return {primary key of the question: text}, without the questions that were not displayed to the user.
        """
        return {question.pk: self.cleaned_data[name] for name, question in self.questions.items() if name in self.data}


class RoundForm(QuestionsForm):
    """
    Preparation of a round.
    """

    max_length = 150
    introduction = forms.CharField(
        label="Introduction (facultative)", required=False, widget=forms.Textarea({"rows": 2})
    )

    def __init__(self, *args, round, **kwargs):
        super().__init__(*args, round=round, **kwargs)
        self.initial = {name: question.text for name, question in self.questions.items()}
        self.initial["introduction"] = round.introduction


class AnswersForm(QuestionsForm):
    max_length = 100

    def __init__(self, *args, player=None, **kwargs):
        super().__init__(*args, **kwargs)
        if player:
            answers = player.answers.filter(question__in=self.questions.values())
            self.initial = {f"question-{answer.question_id}": answer.text for answer in answers}


class DeadlineForm(forms.Form):
    deadline = forms.DateTimeField(label="Clôture", widget=DateTimeInput)


class GuestForm(forms.Form):
    name = forms.CharField(label="Inviter une personne sans compte", min_length=2, max_length=20)
