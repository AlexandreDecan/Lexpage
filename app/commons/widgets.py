from django.forms import widgets


class DateInput(widgets.DateInput):
    """Native browser date picker (<input type="date">), which always exchanges ISO 8601 dates."""

    input_type = "date"

    def __init__(self, attrs=None):
        super().__init__(attrs, format="%Y-%m-%d")
