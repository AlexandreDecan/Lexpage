"""
CSV format of the events, shared by the export (administration) and by the command import_events.
"""

import csv
import io

from .models import Event

# Header of the column: field of the model
COLUMNS = {
    "titre": "title",
    "type": "type",
    "dates": "dates",
    "lien": "url",
    "source": "source",
    "état": "status",
}
DATES_SEPARATOR = ", "


def dump_events(events):
    """Return the CSV of these events."""
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(COLUMNS)
    for event in events:
        writer.writerow(
            [
                event.title,
                event.get_type_display(),
                DATES_SEPARATOR.join(event.dates),
                event.url,
                event.source,
                event.get_status_display(),
            ]
        )
    return output.getvalue()


def _parse_choice(choices, label):
    values = {name: value for value, name in choices}
    if label not in values:
        raise ValueError(f"'{label}' is not one of: {', '.join(values)}")
    return values[label]


def load_events(text):
    """
    Yield (line number, {field: value}) for each event of a CSV, with the fields whose column is in the file.
    Raise ValueError if the header or a value is not valid.
    """
    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    header = reader.fieldnames or []
    unknown = [name for name in header if name not in COLUMNS]
    if unknown or "titre" not in header:
        raise ValueError(f"Invalid header, expected 'titre' and any of: {', '.join(COLUMNS)}")

    for row in reader:
        line = reader.line_num
        if None in row or None in row.values():
            raise ValueError(f"Line {line}: {len(header)} columns expected")
        fields = {COLUMNS[name]: value.strip() for name, value in row.items()}
        try:
            if "type" in fields:
                fields["type"] = _parse_choice(Event.TYPE_CHOICES, fields["type"])
            if "status" in fields:
                fields["status"] = _parse_choice(Event.STATUS_CHOICES, fields["status"])
        except ValueError as error:
            raise ValueError(f"Line {line}: {error}") from error
        if "dates" in fields:
            fields["dates"] = [date.strip() for date in fields["dates"].split(",") if date.strip()]
        yield line, fields
