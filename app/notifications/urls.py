from django.urls import path

from .api import NotificationApiView, NotificationMarkApiView, NotificationsListApiView
from .views import ShowView

urlpatterns = [
    path("api/notification/<int:pk>", NotificationApiView.as_view(), name="notification_api_dismiss"),
    path("api/notification/<int:pk>/read", NotificationMarkApiView.as_view(), name="notification_api_mark_read"),
    path(
        "api/notification/<int:pk>/unread",
        NotificationMarkApiView.as_view(read=False),
        name="notification_api_mark_unread",
    ),
    path("api/notifications", NotificationsListApiView.as_view(), name="notifications_api_list"),
    path("<int:pk>", ShowView.as_view(), name="notification_show"),
]
