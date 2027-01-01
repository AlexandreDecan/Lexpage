from datetime import date

from django.utils.timezone import now
from django.views.generic import RedirectView
from django.views.generic.dates import MonthArchiveView


class CurrentMonthRedirectView(RedirectView):
    """
    Redirect to the monthly archives (`pattern_name`, with `year` and `month` arguments) of the current month.
    The current month is computed for each request, not when the URLconf is loaded.
    """

    permanent = False

    def get_redirect_url(self, *args, **kwargs):
        today = now().date()
        return super().get_redirect_url(*args, year=today.year, month=today.month, **kwargs)


class MonthlyArchiveView(MonthArchiveView):
    """
    Display the objects of a month, with the other years and months to choose from (see `_archives_nav.html`).
    """

    month_format = "%m"
    make_object_list = True
    allow_empty = True

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        current = date(int(self.get_year()), int(self.get_month()), 1)
        months = {(month.year, month.month) for month in self.get_queryset().dates(self.date_field, "month")}

        # Each year links to the same month or, if it is empty, to the closest one
        years = {current.year: current}
        for year, month in sorted(months, key=lambda m: (abs(m[1] - current.month), m)):
            years.setdefault(year, date(year, month, 1))

        context["date_current"] = current
        context["year_list"] = [years[year] for year in sorted(years)]
        context["month_list"] = [
            (date(current.year, month, 1), (current.year, month) in months) for month in range(1, 13)
        ]
        return context
