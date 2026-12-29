from django.db import migrations, models


def keep_latest(apps, schema_editor):
    """
    Several notifications may have the same recipient, app and key: only keep the latest one, before the unique
    constraint is restored.
    """
    Notification = apps.get_model("notifications", "Notification")
    latest = (
        Notification.objects.order_by().values("app", "key", "recipient").annotate(pk_max=models.Max("pk"))
    ).values("pk_max")
    Notification.objects.exclude(pk__in=latest).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("notifications", "0001_squashed_0003_auto_20170408_1400"),
    ]

    operations = [
        migrations.AddField(
            model_name="notification",
            name="read_at",
            field=models.DateTimeField(
                blank=True, help_text="Vide si elle n'est pas lue.", null=True, verbose_name="Lue le"
            ),
        ),
        migrations.AlterUniqueTogether(
            name="notification",
            unique_together=set(),
        ),
        migrations.AddIndex(
            model_name="notification",
            index=models.Index(fields=["app", "key", "recipient"], name="notification_lookup"),
        ),
        migrations.RunPython(migrations.RunPython.noop, keep_latest),
    ]
