"""Historique des migrations de « profile » : la migration regroupée et une base créée avant elle.

profile.0001_squashed_0005_auto_20170408_1400 remplace 0001_initial à 0005_auto_20170408_1400. La base de production
de l'ancien serveur a appliqué 0001 à 0004, mais pas 0005_auto_20170408_1400 (à sa place, deux migrations générées sur
le serveur et jamais versionnées, au même effet sur le schéma). Django n'utilise alors pas la migration regroupée mais
les migrations remplacées : elles doivent donc rester dans le dépôt, sinon migrate échoue (KeyError dans l'état des
modèles, constaté lors de la répétition de la mise en production sur le dump réel).
"""

from unittest import mock

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.recorder import MigrationRecorder
from django.test import SimpleTestCase

SQUASHED = ("profile", "0001_squashed_0005_auto_20170408_1400")
# Migrations de « profile » enregistrées dans la base de l'ancien serveur (noms seulement).
OLD_SERVER_PROFILE = [
    "0001_initial",
    "0002_auto_20151107_1548",
    "0003_profile_theme",
    "0004_auto_20151221_1435",  # jamais versionnée
    "0004_auto_20151222_1053",
    "0005_auto_20160124_1051",  # jamais versionnée
]


def other_apps_applied():
    """Toutes les migrations des autres applications, comme sur une base à jour."""
    return {key for key in MigrationLoader(None, ignore_no_migrations=True).graph.nodes if key[0] != "profile"}


def executor_for(applied):
    """MigrationExecutor dont l'historique enregistré est `applied`, sans accès à la base."""
    with mock.patch.object(MigrationRecorder, "applied_migrations", return_value=dict.fromkeys(applied)):
        return MigrationExecutor(connection)


def profile_plan(executor):
    plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
    return [migration.name for migration, _backwards in plan if migration.app_label == "profile"]


class ProfileMigrationHistoryTests(SimpleTestCase):
    def test_old_server_history_migrates(self):
        applied = other_apps_applied() | {("profile", name) for name in OLD_SERVER_PROFILE}
        executor = executor_for(applied)
        self.assertNotIn(SQUASHED, executor.loader.graph.nodes)
        self.assertEqual(
            profile_plan(executor),
            ["0005_auto_20170408_1400", "0002_auto_20171206_0943", "0003_alter_profile_avatar"],
        )
        # L'état final des modèles se construit (c'est là que migrate échouait, avec une KeyError).
        state = executor.loader.project_state()
        self.assertIn("theme", state.models["profile", "profile"].fields)

    def test_new_database_uses_the_squashed_migration(self):
        executor = executor_for(set())
        self.assertIn(SQUASHED, executor.loader.graph.nodes)
        self.assertEqual(
            profile_plan(executor),
            ["0001_squashed_0005_auto_20170408_1400", "0002_auto_20171206_0943", "0003_alter_profile_avatar"],
        )

    def test_up_to_date_database_has_nothing_to_apply(self):
        executor = executor_for(MigrationLoader(None, ignore_no_migrations=True).graph.nodes)
        self.assertEqual(profile_plan(executor), [])
