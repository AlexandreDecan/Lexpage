"""
Annule les migrations qu'une autre version de l'application ne connaît pas.

Lancé par deploy/update.sh DANS une image de l'application, avec python -c "<ce fichier>" MODE [APP.MIGRATION ...] :
    known   affiche les migrations contenues dans cette image (à lancer dans l'ANCIENNE image)
    plan    affiche les migrations à annuler, sans rien modifier (dans la NOUVELLE image, seule à savoir les annuler)
    apply   les annule, de la plus récente à la plus ancienne
Les arguments de plan et apply sont les migrations connues de l'ancienne image. Rien n'est affiché s'il n'y a rien à
annuler. Chaque migration est annulée dans sa propre transaction.
"""

import sys

import django
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.loader import MigrationLoader


def names(keys):
    return ", ".join(".".join(key) for key in sorted(keys))


def progress(action, migration=None, fake=False):
    if action == "unapply_success":
        print(f"  annulée : {migration}", flush=True)


def undo(known, apply):
    executor = MigrationExecutor(connection, progress)
    loader = executor.loader
    # Une migration absente des deux images est un reste d'une version bien plus ancienne : elle n'est pas concernée.
    added = {key for key in loader.applied_migrations if key in loader.disk_migrations and ".".join(key) not in known}
    if not added:
        return

    # Une migration regroupée est enregistrée comme appliquée sans avoir été exécutée : l'annuler viderait la base.
    squashed = {key for key in added if loader.disk_migrations[key].replaces}
    if squashed:
        sys.exit(f"Migrations regroupées (squash), impossibles à annuler sans risque : {names(squashed)}")

    # Cible : pour chaque application, ce qui précède ses migrations ajoutées (None : tout annuler).
    targets = set()
    for key in added:
        parents = {parent.key for parent in loader.graph.node_map[key].parents if parent.key[0] == key[0]}
        targets |= (parents - added) if parents else {(key[0], None)}
    targets = sorted(targets, key=str)

    plan = executor.migration_plan(targets)
    planned = {(migration.app_label, migration.name) for migration, backwards in plan if backwards}
    if planned != added or len(plan) != len(added):
        sys.exit(f"Annulation ambiguë. Migrations ajoutées : {names(added)}. Plan de Django : {names(planned)}.")
    irreversible = {
        (migration.app_label, migration.name)
        for migration, _ in plan
        if not all(operation.reversible for operation in migration.operations)
    }
    if irreversible:
        sys.exit(f"Migrations irréversibles : {names(irreversible)}")

    if apply:
        executor.migrate(targets, plan=plan)
    else:
        for migration, _ in plan:
            print(f"  {migration}")


def main(mode, *known):
    django.setup()
    if mode == "known":
        for key in sorted(MigrationLoader(None).disk_migrations):
            print(".".join(key))
    elif mode in ("plan", "apply") and known:
        undo(set(known), apply=mode == "apply")
    else:
        sys.exit("usage : undo-migrations.py known | plan APP.MIGRATION... | apply APP.MIGRATION...")


if __name__ == "__main__":
    main(*sys.argv[1:])
