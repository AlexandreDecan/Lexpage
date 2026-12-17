from django.utils.timezone import now
from django.views.generic import RedirectView


class CurrentMonthRedirectView(RedirectView):
    """
    Redirect to the monthly archives (`pattern_name`, with `year` and `month` arguments) of the current month.
    The current month is computed for each request, not when the URLconf is loaded.
    """

    permanent = False

    def get_redirect_url(self, *args, **kwargs):
        today = now().date()
        return super().get_redirect_url(*args, year=today.year, month=today.month, **kwargs)
