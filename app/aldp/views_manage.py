"""
Pages of those who run the seasons.
"""

import hashlib

from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.functional import cached_property
from django.utils.html import format_html, format_html_join
from django.views.generic import TemplateView, View
from django.views.generic.edit import FormView

from board.forms import MessageForm
from board.models import Flag, Message

from . import counting, game, texts
from .forms import DeadlineForm, GuestForm, RoundForm, SeasonForm
from .game import Refused
from .models import Player, Season
from .results import Results


class ManageMixin(PermissionRequiredMixin):
    """
    Restrict a view to those who run the seasons, and tell them why an action is refused.
    """

    permission_required = "aldp.can_manage"
    refused_url = None  # by default, the same page after a form, or the main one if this page cannot be displayed

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            # Raise 404 rather than 403, as for the other views restricted to the staff
            raise Http404
        return super().handle_no_permission()

    def dispatch(self, request, *args, **kwargs):
        try:
            return super().dispatch(request, *args, **kwargs)
        except Refused as error:
            messages.error(request, str(error))
            return redirect(self.refused_url or (request.path if request.method == "POST" else "aldp_play"))

    @cached_property
    def season(self):
        season = Season.objects.current()
        if season is None:
            raise Refused("Aucune saison n'est en cours.")
        return season

    @property
    def site(self):
        return f"{self.request.scheme}://{self.request.get_host()}"

    def confirm(self, text, message):
        """
        Tell the user that something was done, with a link to the message that was posted on the forum. There is no
        redirection to this message, because reading it marks the previous ones as read: if other people wrote messages
        that the user has not read yet, the first link leads to them.
        """
        user, thread = self.request.user, message.thread
        flag = Flag.objects.filter(user=user, thread=thread).select_related("message").first()
        unread = Message.objects.filter(thread=thread, date__lt=message.date).exclude(author=user)
        if flag:
            unread = unread.filter(date__gt=flag.message.date)

        if unread.exists():
            first = reverse("board_thread_show_unread", args=[thread.pk]) if flag else thread.get_absolute_url()
            links = [
                (first, "Lire à partir du premier non lu"),
                (message.get_absolute_url(), "Voir directement le message généré"),
            ]
        else:
            links = [(message.get_absolute_url(), "Voir le message généré")]
        # Single quotes, because _messages.html inserts this text in a JavaScript string with double quotes
        links = format_html_join(" · ", "<a class='alert-link' href='{}'>{}</a>", links)
        messages.success(self.request, format_html("{} {}", text, links))


class SeasonCreateView(ManageMixin, FormView):
    permission_required = "aldp.can_create"
    template_name = "aldp/season_create.html"
    form_class = SeasonForm

    def get(self, request, *args, **kwargs):
        if Season.objects.current():
            raise Refused("Une saison est déjà en cours.")
        return super().get(request, *args, **kwargs)

    def form_valid(self, form):
        message = game.start_season(form.instance, self.request.user, self.site)
        self.confirm("La saison est créée, il reste à préparer ses questions.", message)
        return redirect("aldp_round_prepare")


class RoundPrepareView(ManageMixin, FormView):
    """
    Introduction and questions of the rounds that are not launched yet, and launch of the first of them.
    """

    template_name = "aldp/round_prepare.html"
    form_class = RoundForm

    @cached_property
    def rounds(self):
        rounds = list(self.season.rounds.upcoming())
        if not rounds:
            raise Refused("Toutes les manches de la saison sont lancées.")
        return rounds

    @cached_property
    def round(self):
        number = self.kwargs.get("number", self.rounds[0].number)
        for round in self.rounds:
            if round.number == number:
                return round
        raise Http404

    def get_form_kwargs(self):
        return super().get_form_kwargs() | {"round": self.round}

    def get_context_data(self, **kwargs):
        return super().get_context_data(**kwargs) | {
            "rounds": self.rounds,
            "round": self.round,
            "without_introduction": not self.round.introduction.strip(),
            "missing": self.round.questions.filter(text="").count(),
            "can_launch": self.round == self.rounds[0] and not self.season.rounds.running().exists(),
            "deadline_form": DeadlineForm(initial={"deadline": self.season.default_deadline()}),
        }

    def form_valid(self, form):
        number = self.round.number
        game.prepare_round(number, form.cleaned_data["introduction"], form.texts())
        if "launch" in self.request.POST:
            deadline_form = DeadlineForm(self.request.POST)
            if not deadline_form.is_valid():
                raise Refused("La date de clôture n'est pas valide : la manche n'a pas été lancée.")
            deadline = deadline_form.cleaned_data["deadline"]
            message = game.launch_round(number, deadline, self.request.user, self.site)
            self.confirm(f"La manche {number} est lancée.", message)
            return redirect("aldp_round_end")
        messages.success(self.request, "La manche est enregistrée.")
        return redirect("aldp_round_prepare", number=number)


class PlayersView(ManageMixin, FormView):
    """
    Players of the season, with the number of answers they gave in each round, and invitation of the guests.
    """

    template_name = "aldp/players.html"
    form_class = GuestForm

    def get_context_data(self, **kwargs):
        rounds = self.season.rounds.exclude(date_launched=None).reverse()
        counts = [round.answer_counts() for round in rounds]
        players = sorted(
            self.season.players.select_related("user__profile"),
            key=lambda player: (player.is_guest, counting.normalize(str(player))),
        )
        return super().get_context_data(**kwargs) | {
            "season": self.season,
            "rounds": rounds,
            "rows": [(player, [count.get(player.pk, 0) for count in counts]) for player in players],
            "site": self.site,
        }

    def form_valid(self, form):
        player = game.invite(form.cleaned_data["name"], self.request.user)
        messages.success(self.request, f"{player} peut jouer avec son lien personnel, qu'il reste à lui envoyer.")
        return redirect("aldp_players")


class GuestLinkView(ManageMixin, View):
    """
    Replace the personal link of a guest.
    """

    def post(self, request, pk):
        player = get_object_or_404(Player.objects.exclude(key=""), pk=pk, season=self.season)
        player.renew_key()
        player.save()
        messages.success(request, f"Le lien de {player} a changé, l'ancien ne fonctionne plus.")
        return redirect("aldp_players")


class RoundEndView(ManageMixin, TemplateView):
    """
    Entry point of the end of a round: extend it while it is open, count the votes when it is closed, then choose what
    to do next once its results are published.
    """

    template_name = "aldp/round_end.html"

    def get(self, request, *args, **kwargs):
        round = self.season.rounds.exclude(date_launched=None).last()
        if round is None:
            raise Refused("Aucune manche n'est lancée.")
        if round.is_closed:
            with transaction.atomic():
                question = game.lock_closed_round().questions.filter(is_counted=False).first()
            return redirect("aldp_round_count", question=question.pk) if question else redirect("aldp_round_publish")

        counts = round.answer_counts()
        context = self.get_context_data(
            season=self.season,
            round=round,
            player_count=self.season.players.count(),
            participants=len(counts),
            complete=sum(count == self.season.question_count for count in counts.values()),
            deadline_form=DeadlineForm(initial={"deadline": round.deadline}),
            published=self.season.rounds.published(),
            next_round=self.season.rounds.upcoming().first(),
        )
        return self.render_to_response(context)

    def post(self, request, *args, **kwargs):
        form = DeadlineForm(request.POST)
        if not form.is_valid():
            raise Refused("La date n'est pas valide : la manche n'a pas été prolongée.")
        game.extend_round(form.cleaned_data["deadline"])
        messages.success(request, "La manche est prolongée.")
        return redirect(request.path)


class RoundCountView(ManageMixin, TemplateView):
    """
    Groups of equivalent answers to a question of the closed round. The players must not be displayed here.
    """

    template_name = "aldp/round_count.html"
    refused_url = "aldp_round_end"

    @cached_property
    def question(self):
        return get_object_or_404(game.lock_closed_round().questions, pk=self.kwargs["question"])

    @transaction.atomic
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        questions = self.question.round.questions.all()
        groups = counting.sorted_groups(self.question)
        return super().get_context_data(**kwargs) | {
            "round": self.question.round,
            "question": self.question,
            "questions": questions,
            "counted": sum(question.is_counted for question in questions),
            "groups": groups,
            "has_choices": any(len(group.variants) > 1 and not group.is_trash for group in groups),
        }

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        data = request.POST
        labels = {name.removeprefix("label-"): label for name, label in data.items() if name.startswith("label-")}
        counting.set_labels(self.question, labels)
        if "merge" in data:
            counting.merge(self.question, data.getlist("group"))
        elif "discard" in data:
            counting.discard(self.question, data.getlist("group"))
        elif "detach" in data:
            counting.detach(self.question, data["detach"])
        elif "next" in data:
            self.question.is_counted = True
            self.question.save()
            following = self.question.round.questions.filter(position__gt=self.question.position).first()
            return redirect("aldp_round_count", question=following.pk) if following else redirect("aldp_round_end")
        return redirect(request.path)


class ForumMessageView(ManageMixin, FormView):
    """
    Preview of the results, with a message for the forum that is generated from them and can be modified before it is
    posted. Nothing is posted if the results changed since the page was displayed: the message may be wrong.
    """

    form_class = MessageForm
    refused_url = "aldp_round_end"
    generate = None  # function that returns the message, given the results and the site

    @cached_property
    def results(self):
        """
        The results to preview. The season is locked: they cannot change until the end of the request.
        """
        raise NotImplementedError

    @cached_property
    def text(self):
        return self.generate(self.results, self.site)

    @cached_property
    def fingerprint(self):
        return hashlib.sha256(self.text.encode()).hexdigest()

    def get_initial(self):
        return {"text": self.text}

    def get_context_data(self, **kwargs):
        return super().get_context_data(**kwargs) | {"results": self.results, "fingerprint": self.fingerprint}

    @transaction.atomic
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        form = self.get_form()
        if form.is_valid() and request.POST.get("fingerprint") != self.fingerprint:
            form.add_error(None, "Les résultats ont changé entre-temps : vérifiez-les, et adaptez votre message.")
        return self.form_valid(form) if form.is_valid() else self.form_invalid(form)


class RoundPublishView(ForumMessageView):
    template_name = "aldp/round_publish.html"
    generate = staticmethod(texts.round_summary)

    @cached_property
    def results(self):
        round = game.lock_closed_round()
        if round.questions.filter(is_counted=False).exists():
            raise Refused("Il reste des questions à dépouiller.")
        return Results(round.season, preview=round)

    def get_context_data(self, **kwargs):
        return super().get_context_data(**kwargs) | {
            "round": self.results.rounds[-1],
            **self.results.participation(),
        }

    def form_valid(self, form):
        message = game.publish_round(form.cleaned_data["text"], self.request.user)
        self.confirm("Les résultats sont publiés.", message)
        return redirect("aldp_round_end")


class SeasonEndView(ForumMessageView):
    template_name = "aldp/season_end.html"
    generate = staticmethod(texts.season_end)

    @cached_property
    def results(self):
        return Results(game.lock_idle_season())

    def form_valid(self, form):
        message = game.end_season(form.cleaned_data["text"], self.request.user)
        self.confirm("La saison est terminée.", message)
        return redirect(self.results.season)
