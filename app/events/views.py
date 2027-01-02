import calendar
import datetime

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.http import Http404
from django.views.generic.edit import CreateView

from helpers.dates import today

from .forms import EventProposalForm
from .models import Event, event_team


class EventListView(CreateView):
    """
    Display the visible events of a month. Members can also propose an event.
    """

    form_class = EventProposalForm
    template_name = "events/list.html"

    def dispatch(self, request, *args, **kwargs):
        if not settings.ALMANAC_ENABLED:
            raise Http404
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.path)
        return super().post(request, *args, **kwargs)

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "author": self.request.user}

    def form_valid(self, form):
        form.instance.status = Event.STATUS_PROPOSED
        response = super().form_valid(form)
        self.object.notify_proposal(self.request.user)
        messages.success(self.request, "Merci ! Votre proposition sera affichée une fois validée.")
        return response

    def get_success_url(self):
        # Without an anchor, the browser would keep the one of the form, far from the message of success
        return f"{self.request.path}#top"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        year, month = self.kwargs["year"], self.kwargs["month"]
        current_year = today().year
        # The past years that have events of their own, the current one and the next three
        years = {past for past in Event.objects.visible().years() if past < current_year}
        years.update(range(current_year, current_year + 4), [year])
        try:
            # See _archives_nav.html
            context["date_current"] = datetime.date(year, month, 1)
            context["year_list"] = [datetime.date(number, month, 1) for number in sorted(years)]
            context["month_list"] = [(datetime.date(year, number, 1), True) for number in range(1, 13)]
        except ValueError as error:
            raise Http404 from error

        dates = [datetime.date(year, month, day + 1) for day in range(calendar.monthrange(year, month)[1])]
        events = list(Event.objects.visible().on(*dates))
        days = [(date, [event for event in events if event.is_on(date)]) for date in dates]
        context["day_list"] = [(date, day_events) for date, day_events in days if day_events]
        context["event_team"] = event_team()
        return context
