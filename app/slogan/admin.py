from django.contrib import admin
from django.db.models import TextField
from django.forms.widgets import TextInput

from .models import Slogan


class SloganAdmin(admin.ModelAdmin):  # pragma: no cover
    list_display = ("author", "slogan", "date", "is_visible")
    search_fields = ("slogan",)
    date_hierarchy = "date"
    list_filter = ("is_visible",)
    list_editable = (
        "slogan",
        "is_visible",
    )

    formfield_overrides = {
        TextField: {"widget": TextInput},
    }


admin.site.register(Slogan, SloganAdmin)
