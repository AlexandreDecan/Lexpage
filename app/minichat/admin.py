from django.contrib import admin

from .models import Message


class MessageAdmin(admin.ModelAdmin):  # pragma: no cover
    list_display = ("user", "text", "date")
    search_fields = ("user__username", "text")
    ordering = ("-date",)
    date_hierarchy = "date"
    list_editable = ("text",)
    autocomplete_fields = ("user",)


admin.site.register(Message, MessageAdmin)
