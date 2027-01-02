from django.db import migrations


def replace_null_themes(apps, schema_editor):
    apps.get_model("profile", "Profile").objects.filter(theme=None).update(theme="")


class Migration(migrations.Migration):
    """
    Add the NOT NULL constraint left out of 0005, which only changed the state known by Django.

    NULL values are replaced again: the previous version of the code may have written some after 0005, during the
    deployment or after a rollback.
    """

    dependencies = [
        ("profile", "0005_profile_theme_without_null"),
    ]

    operations = [
        migrations.RunPython(replace_null_themes, migrations.RunPython.noop),
        # AlterField would do nothing, as the field does not change between the two states.
        migrations.RunSQL(
            "ALTER TABLE profile_profile ALTER COLUMN theme SET NOT NULL",
            "ALTER TABLE profile_profile ALTER COLUMN theme DROP NOT NULL",
        ),
    ]
