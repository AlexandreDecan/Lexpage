from django import template
from django.db.models import Exists, OuterRef
from django.utils.dateformat import format

from ..models import Round, Season

register = template.Library()


@register.filter
def names(values):
    """
    Enumerate the values: "A, B et C".
    """
    *first, last = [str(value) for value in values] or [""]
    return f"{', '.join(first)} et {last}" if first else last


@register.filter
def plain(value):
    """
    Neutralize the BBCode tags and the mentions in what the players write (answers, names of the guests), which is
    posted on the forum by someone else.
    """
    return str(value).translate({ord("["): "(", ord("]"): ")", ord("@"): "＠"})


@register.simple_tag
def period(start, end):
    """
    Format two dates as "Du 7 au 14 décembre 2026", without repeating the month and the year.
    """
    if start.date() == end.date():
        return f"Le {format(start, 'j F Y')}"
    if start.year != end.year:
        start_format = "j F Y"
    else:
        start_format = "j F" if start.month != end.month else "j"
    return f"Du {format(start, start_format)} au {format(end, 'j F Y')}"


@register.simple_tag
def latest_season():
    """
    Return the last season, with what the links of the menu depend on. This is a single query, as it is on every page.
    """
    rounds = Round.objects.filter(season=OuterRef("pk"))
    return Season.objects.annotate(
        has_upcoming=Exists(rounds.upcoming()),
        has_launched=Exists(rounds.exclude(date_launched=None)),
        has_published=Exists(rounds.published()),
    ).last()


@register.inclusion_tag("aldp/_ranking.html", takes_context=True)
def ranking(context, results, order="season"):
    """
    Display the ranking, sorted by the total of the "season" or by the points of the last "round".
    """
    return {"ranking": results.ranking(order), "rounds": results.rounds, "order": order, "me": context.get("me")}
