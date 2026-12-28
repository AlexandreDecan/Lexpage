from django.urls import include, path

from .views import (
    GuestPlayView,
    LatestRankingView,
    LatestRoundView,
    PlayView,
    RankingView,
    RoundView,
    RulesView,
    SeasonListView,
    SeasonRedirectView,
)
from .views_manage import (
    GuestLinkView,
    PlayersView,
    RoundCountView,
    RoundEndView,
    RoundPrepareView,
    RoundPublishView,
    SeasonCreateView,
    SeasonEndView,
)

season_patterns = [
    path("", SeasonRedirectView.as_view(), name="aldp_season"),
    path("classement/", RankingView.as_view(), name="aldp_ranking"),
    path("manche-<int:number>/", RoundView.as_view(), name="aldp_round"),
]

manage_patterns = [
    path("nouvelle-saison/", SeasonCreateView.as_view(), name="aldp_season_create"),
    path("joueurs/", PlayersView.as_view(), name="aldp_players"),
    path("joueurs/<int:pk>/lien/", GuestLinkView.as_view(), name="aldp_guest_link"),
    path("manches/", RoundPrepareView.as_view(), name="aldp_round_prepare"),
    path("manches/<int:number>/", RoundPrepareView.as_view(), name="aldp_round_prepare"),
    path("fin-de-manche/", RoundEndView.as_view(), name="aldp_round_end"),
    path("fin-de-manche/question/<int:question>/", RoundCountView.as_view(), name="aldp_round_count"),
    path("fin-de-manche/confirmation/", RoundPublishView.as_view(), name="aldp_round_publish"),
    path("fin-de-saison/", SeasonEndView.as_view(), name="aldp_season_end"),
]

urlpatterns = [
    path("", PlayView.as_view(), name="aldp_play"),
    path("invite/<str:key>/", GuestPlayView.as_view(), name="aldp_guest"),
    path("regles/", RulesView.as_view(), name="aldp_rules"),
    path("classement/", LatestRankingView.as_view(), name="aldp_latest_ranking"),
    path("manches/", LatestRoundView.as_view(), name="aldp_latest_round"),
    path("saisons/", SeasonListView.as_view(), name="aldp_seasons"),
    path("saison-<int:season>/", include(season_patterns)),
    path("animation/", include(manage_patterns)),
]
