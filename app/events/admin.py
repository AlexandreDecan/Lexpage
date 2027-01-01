from django.contrib import admin
from django.contrib.postgres.fields import ArrayField
from django.forms.widgets import Textarea
from django.http import HttpResponse

from .csv_format import dump_events
from .models import Event


class EventAdmin(admin.ModelAdmin):
    list_display = ("title", "type", "next_date", "source", "status")
    list_editable = ("status",)
    list_filter = ("status", "type")
    search_fields = ("title", "source", "dates")

    actions = ["export"]

    formfield_overrides = {
        ArrayField: {"widget": Textarea(attrs={"rows": 4})},
    }

    @admin.display(description="Prochaine date")
    def next_date(self, event):
        return event.next_date()

    @admin.action(description="Exporter en CSV", permissions=["view"])
    def export(self, request, queryset):
        # The byte order mark tells spreadsheets that the file is in UTF-8
        response = HttpResponse(dump_events(queryset).encode("utf-8-sig"), content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="events.csv"'
        return response


admin.site.register(Event, EventAdmin)
