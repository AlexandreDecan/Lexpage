from django.urls import path

from .api import NotificationApiView, NotificationsListApiView
from .views import ShowView

urlpatterns = [
    path("api/notification/<int:pk>", NotificationApiView.as_view(), name="notification_api_dismiss"),
    path("api/notifications", NotificationsListApiView.as_view(), name="notifications_api_list"),
    path("<int:pk>", ShowView.as_view(), name="notification_show"),
]
