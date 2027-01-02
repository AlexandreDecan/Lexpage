from django.contrib import admin

from .models import Player, Question, Round, Season


class SeasonAdmin(admin.ModelAdmin):  # pragma: no cover
    autocomplete_fields = ("creator", "thread", "closing_message")
    list_display = ("number", "title", "creator", "date_created", "date_ended")
    list_display_links = ("number", "title")
    search_fields = ("title",)


class QuestionInline(admin.TabularInline):  # pragma: no cover
    model = Question
    extra = 0


class RoundAdmin(admin.ModelAdmin):  # pragma: no cover
    autocomplete_fields = ("season", "summary")
    inlines = (QuestionInline,)
    list_display = ("season", "number", "date_launched", "deadline", "date_published")
    list_filter = ("season",)
    search_fields = ("introduction", "questions__text")


class PlayerAdmin(admin.ModelAdmin):
    """
    Setting the account of a guest makes them a regular player, whose personal link no longer works.
    """

    autocomplete_fields = ("season", "user", "invited_by")
    list_display = ("name", "season", "user", "is_guest", "date_joined")
    list_filter = ("season",)
    search_fields = ("name", "user__username")

    @admin.display(description="Invité ?", boolean=True)
    def is_guest(self, player):
        return player.is_guest


# The answers are not registered on purpose: nobody can read them before the end of a round, nor know who wrote them
# while they are counted, not even the administrators, who may play.
admin.site.register(Season, SeasonAdmin)
admin.site.register(Round, RoundAdmin)
admin.site.register(Player, PlayerAdmin)
