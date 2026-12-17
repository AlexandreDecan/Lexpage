from django.contrib import admin

from .models import Notification


class NotificationAdmin(admin.ModelAdmin):  # pragma: no cover
    model = Notification
    list_display = ("title", "app", "recipient", "date")
    search_fields = ("app", "key", "title")
    date_hierarchy = "date"


admin.site.register(Notification, NotificationAdmin)
