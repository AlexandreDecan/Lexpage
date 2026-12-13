"""
Supprime du répertoire des statiques de l'hôte les fichiers HACHÉS devenus inutiles.

Lancé par deploy/prune-static.sh DANS l'image de l'application (utilisateur 10001, propriétaire des fichiers), avec :
    python -I -c "<ce fichier>" RÉPERTOIRE --manifest FICHIER [--manifest FICHIER ...] [--dry-run]
Chaque --manifest est un staticfiles.json (« - » : entrée standard) ; les fichiers cités par l'un d'eux (nom d'origine
et nom haché) sont conservés. Sont supprimés les fichiers dont le nom se termine par un hachage de contenu de
ManifestStaticFilesStorage (« style.0123456789ab.css ») qui ne figurent dans aucun manifeste.

Jamais touchés : tout ce qui est sous images/avatars/ (avatars envoyés par les utilisateurs), les fichiers dont le nom
n'est pas haché (noms d'origine, staticfiles.json), les liens symboliques et les répertoires.
"""

import json
import os
import re
import sys

HASHED = re.compile(r"\.[0-9a-f]{12}(\.[A-Za-z0-9_-]+)?$")
PROTECTED = "images/avatars"
MINIMUM_KEPT = 10  # garde-fou : un manifeste quasi vide signale une erreur, pas un site sans statiques
EXAMPLES = 10


def manifest_names(data):
    """Noms d'origine et noms hachés cités par un manifeste."""
    paths = data.get("paths", {})
    return set(paths) | set(paths.values())


def is_protected(relative):
    return relative == PROTECTED or relative.startswith(PROTECTED + "/")


def stale_files(static_dir, keep):
    """Chemins relatifs (avec « / ») des fichiers hachés absents de `keep`, hors avatars."""
    for root, dirs, files in os.walk(static_dir):
        relative_root = os.path.relpath(root, static_dir).replace(os.sep, "/")
        prefix = "" if relative_root == "." else relative_root + "/"
        dirs[:] = [name for name in dirs if not is_protected(prefix + name)]
        for name in files:
            relative = prefix + name
            if is_protected(relative) or not HASHED.search(name) or relative in keep:
                continue
            if os.path.islink(os.path.join(root, name)):
                continue
            yield relative


def main(argv):
    dry_run = "--dry-run" in argv
    manifests = []
    arguments = [argument for argument in argv if argument != "--dry-run"]
    static_dir = arguments.pop(0)
    while arguments:
        if arguments.pop(0) != "--manifest" or not arguments:
            sys.exit("usage : prune-static.py RÉPERTOIRE --manifest FICHIER [--manifest FICHIER ...] [--dry-run]")
        source = arguments.pop(0)
        if source == "-":
            manifests.append(json.load(sys.stdin))
        else:
            with open(source, encoding="utf-8") as handle:
                manifests.append(json.load(handle))

    keep = set()
    for data in manifests:
        keep |= manifest_names(data)
    if len(keep) < MINIMUM_KEPT:
        sys.exit(f"Manifestes suspects ({len(keep)} fichiers cités seulement) : rien n'est supprimé.")

    stale = sorted(stale_files(static_dir, keep))
    size = 0
    for relative in stale:
        size += os.path.getsize(os.path.join(static_dir, relative))
    print(f"Fichiers cités par les manifestes (courant et précédent) : {len(keep)}")
    print(f"Fichiers hachés obsolètes : {len(stale)} ({size / 1024 / 1024:.1f} Mo)")
    for relative in stale[:EXAMPLES]:
        print(f"  {relative}")
    if len(stale) > EXAMPLES:
        print(f"  ... et {len(stale) - EXAMPLES} autre(s)")
    if dry_run:
        print("(--dry-run : rien n'est supprimé)")
        return
    for relative in stale:
        assert not is_protected(relative), relative
        os.remove(os.path.join(static_dir, relative))
    print(f"{len(stale)} fichier(s) supprimé(s).")


if __name__ == "__main__":
    main(sys.argv[1:])
