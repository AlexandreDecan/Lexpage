from django.contrib import admin

from .models import Message, MessageBox, Thread


class MessageAdmin(admin.ModelAdmin):  # pragma: no cover
    date_hierarchy = "date"
    search_fields = ("text",)
    autocomplete_fields = ("author", "thread")


class ThreadAdmin(admin.ModelAdmin):  # pragma: no cover
    list_display = ("title",)
    search_fields = ("title",)
    # Updated by the signals of Message
    readonly_fields = ("last_message",)


class MessageBoxAdmin(admin.ModelAdmin):  # pragma: no cover
    list_display = ("user", "thread", "is_read", "status")
    date_hierarchy = "date_read"
    autocomplete_fields = ("user", "thread")


admin.site.register(MessageBox, MessageBoxAdmin)
admin.site.register(Thread, ThreadAdmin)
admin.site.register(Message, MessageAdmin)
