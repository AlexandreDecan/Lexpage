from django.contrib import admin

from .models import Notification


class NotificationAdmin(admin.ModelAdmin):  # pragma: no cover
    model = Notification
    list_display = ("title", "app", "recipient", "date", "read_at")
    list_filter = (("read_at", admin.EmptyFieldListFilter),)
    search_fields = ("app", "key", "title")
    date_hierarchy = "date"


admin.site.register(Notification, NotificationAdmin)
