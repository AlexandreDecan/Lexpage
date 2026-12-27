from django.urls import path

from .api import UsernamesListView
from .views import EmailConfirmView, ProfileChangeView, ProfileListView, ProfileShowView

urlpatterns = [
    path("edit/", ProfileChangeView.as_view(), name="profile_edit"),
    path("email/<str:token>/", EmailConfirmView.as_view(), name="profile_email_confirm"),
    path("list/", ProfileListView.as_view(), {"page": "last"}, name="profile_list"),
    path("list/<int:page>/", ProfileListView.as_view(), name="profile_list"),
    path("view/<str:username>/", ProfileShowView.as_view(), name="profile_show"),
    path("api/users", UsernamesListView.as_view(), name="profile_api_list"),
]
