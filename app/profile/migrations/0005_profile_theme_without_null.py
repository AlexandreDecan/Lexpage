from django.db import migrations, models


def replace_null_themes(apps, schema_editor):
    apps.get_model("profile", "Profile").objects.filter(theme=None).update(theme="")


class Migration(migrations.Migration):
    """
    The empty string is the only value of an unset theme.

    The column still accepts NULL in the database, so that the previous version of the code, which writes it, works if
    the deployment is rolled back. A later migration will add the NOT NULL constraint.
    """

    dependencies = [
        ("profile", "0004_add_valentin_theme"),
    ]

    operations = [
        migrations.RunPython(replace_null_themes, migrations.RunPython.noop),
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AlterField(
                    model_name="profile",
                    name="theme",
                    field=models.CharField(
                        blank=True,
                        choices=[
                            ("style", "Lexpage"),
                            ("style_nowel", "Nowel"),
                            ("style_st_patrick", "Saint-Patrick"),
                            ("style_halloween", "Halloween"),
                            ("style_valentin", "Saint-Valentin"),
                        ],
                        default="",
                        help_text="Laissez vide pour adopter automatiquement le thème du moment.",
                        max_length=16,
                        verbose_name="Thème",
                    ),
                ),
            ],
        ),
    ]
