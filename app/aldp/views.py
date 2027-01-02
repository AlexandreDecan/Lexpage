from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.generic import RedirectView, TemplateView

from . import game
from .forms import AnswersForm
from .models import Player, Season
from .results import PREFETCH, Results


class RulesView(TemplateView):
    template_name = "aldp/rules.html"

    def get_context_data(self, **kwargs):
        return super().get_context_data(season=Season.objects.current(), **kwargs)


class PlayView(TemplateView):
    """
    The season in progress, its open round with the answers of the current user, and the winners of the previous round.
    """

    template_name = "aldp/play.html"

    def setup(self, request, *args, **kwargs):
        super().setup(request, *args, **kwargs)
        self.season = Season.objects.current()
        self.player = None
        if self.season and request.user.is_authenticated:
            self.player = self.season.players.filter(user=request.user).first()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.season is None:
            return context | {"last_season": Season.objects.last()}

        results = Results(self.season)
        next_round = self.season.rounds.upcoming().first()
        round = self.season.rounds.running().first()
        if round and round.is_open and self.player:
            context["form"] = AnswersForm(round=round, player=self.player)
        return context | {
            "season": self.season,
            "player": self.player,
            "player_count": len(results.players),
            "round": round,
            "next_round": next_round,
            "can_join": self.request.user.is_authenticated and not self.player and bool(round or next_round),
            "can_leave": self.player and self.player.can_leave(),
            "published": results.rounds,
            "previous": results.rounds[-1] if results.rounds else None,
        }

    def post(self, request, *args, **kwargs):
        if self.player is None and not request.user.is_authenticated:
            return redirect_to_login(request.path)
        try:
            if "join" in request.POST and request.user.is_authenticated:
                game.join(request.user)
                messages.success(request, "Vous participez à la saison, bon jeu !")
            elif self.player is None:
                raise game.Refused("Rejoignez d'abord la partie : vos réponses n'ont pas été enregistrées.")
            elif "leave" in request.POST:
                game.leave(self.player)
                messages.success(request, "Vous avez quitté la partie.")
            else:
                self.save_answers()
        except game.Refused as error:
            messages.error(request, str(error))
        return redirect(request.path)

    def save_answers(self):
        round = self.season.rounds.running().first() if self.season else None
        answers = {}
        if round:
            form = AnswersForm(self.request.POST, round=round)
            if not form.is_valid():
                raise game.Refused("Une réponse ne peut pas dépasser 100 caractères : rien n'a été enregistré.")
            answers = form.texts()
        game.save_answers(self.player, answers)
        messages.success(self.request, "Vos réponses sont enregistrées.")


class GuestPlayView(PlayView):
    """
    Same page for a guest, who is only known by the key of the personal link. The address of this page is a secret: it
    is neither indexed nor sent to other sites.
    """

    def setup(self, request, *args, **kwargs):
        super().setup(request, *args, **kwargs)
        self.player = get_object_or_404(Player.objects.select_related("season"), key=kwargs["key"])
        self.season = self.player.season

    def dispatch(self, request, *args, **kwargs):
        response = super().dispatch(request, *args, **kwargs)
        response["Referrer-Policy"] = "same-origin"
        response["X-Robots-Tag"] = "noindex"
        return response

    def get_context_data(self, **kwargs):
        return super().get_context_data(ANALYTICS=False, **kwargs)


class SeasonMixin:
    """
    Results of the season of the URL.
    """

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        season = get_object_or_404(Season, number=self.kwargs["season"])
        results = Results(season)
        user = self.request.user
        return context | {
            "season": season,
            "results": results,
            "me": next((player for player in results.players if user.is_authenticated and player.user == user), None),
        }


class RankingView(SeasonMixin, TemplateView):
    template_name = "aldp/ranking.html"


class RoundView(SeasonMixin, TemplateView):
    template_name = "aldp/round.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        for round in context["results"].rounds:
            if round.number == self.kwargs["number"]:
                return context | {"round": round, "running": round.season.rounds.running().first()}
        raise Http404


class SeasonRedirectView(RedirectView):
    pattern_name = "aldp_ranking"


class LatestRankingView(RedirectView):
    """
    Redirect to the ranking of the season in progress or, if there is none, of the last one.
    """

    def get_redirect_url(self):
        season = Season.objects.last()
        return season.get_absolute_url() if season else reverse("aldp_play")


class LatestRoundView(RedirectView):
    """
    Same as LatestRankingView, for the last published round.
    """

    def get_redirect_url(self):
        season = Season.objects.last()
        round = season.rounds.published().last() if season else None
        return round.get_absolute_url() if round else reverse("aldp_play")


class SeasonListView(TemplateView):
    template_name = "aldp/seasons.html"

    def get_context_data(self, **kwargs):
        seasons = Season.objects.filter(date_ended__isnull=False).order_by("-number")
        seasons = seasons.select_related("thread", "closing_message").prefetch_related(*PREFETCH)
        return super().get_context_data(results_list=[Results(season) for season in seasons], **kwargs)
