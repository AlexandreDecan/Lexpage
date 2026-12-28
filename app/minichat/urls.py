from django.urls import path

from helpers.views import CurrentMonthRedirectView

from .api import MinichatLatestMessagesView, MinichatMessagePostView
from .views import MessageListView

urlpatterns = [
    path(
        "archives/",
        CurrentMonthRedirectView.as_view(pattern_name="minichat_archives"),
        name="minichat_archives",
    ),
    path("archives/<int:year>/<int:month>/", MessageListView.as_view(month_format="%m"), name="minichat_archives"),
    path("post/", MinichatMessagePostView.as_view(), name="minichat_post"),
    path("api/minichat-api-latest", MinichatLatestMessagesView.as_view(), name="minichat_latest_view"),
]
