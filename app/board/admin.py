from django.contrib import admin

from .models import Flag, Message, MessageHistory, Thread


class MessageAdmin(admin.ModelAdmin):  # pragma: no cover
    list_display = ("__str__", "author", "thread", "date")
    list_filter = ("moderated",)
    ordering = ("-date",)
    date_hierarchy = "date"
    search_fields = ("text",)
    autocomplete_fields = ("author",)
    # Messages are edited and moderated on the site, which keeps an history and warns their author
    readonly_fields = ("thread", "text", "moderated")

    def has_add_permission(self, request):
        return False


class ThreadAdmin(admin.ModelAdmin):  # pragma: no cover
    list_display = ("title", "date_created", "number")
    date_hierarchy = "date_created"
    search_fields = ("title",)
    exclude = ("slug",)
    # Updated by the signals of Message
    readonly_fields = ("number", "last_message")


class FlagAdmin(admin.ModelAdmin):  # pragma: no cover
    list_display = ("user", "thread", "message")
    autocomplete_fields = ("user", "thread", "message")


class MessageHistoryAdmin(admin.ModelAdmin):  # pragma: no cover
    list_display = ("edited_by", "message", "date")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


admin.site.register(Flag, FlagAdmin)
admin.site.register(Thread, ThreadAdmin)
admin.site.register(Message, MessageAdmin)
admin.site.register(MessageHistory, MessageHistoryAdmin)
