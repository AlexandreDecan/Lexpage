from django.urls import path

from helpers.views import CurrentMonthRedirectView

from .views import EventListView

urlpatterns = [
    path("", CurrentMonthRedirectView.as_view(pattern_name="event_list"), name="event_list"),
    path("<int:year>/<int:month>/", EventListView.as_view(), name="event_list"),
]
