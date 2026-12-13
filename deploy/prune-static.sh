#!/usr/bin/env bash
# Supprime du répertoire des statiques de l'hôte (LEXPAGE_STATIC_DIR) les fichiers HACHÉS qui ne sont cités ni par le
# manifeste de l'image courante, ni par celui de l'image précédente (celle de `update.sh --rollback`).
# À lancer de temps en temps (après quelques mises à jour) : static-sync copie les statiques de façon ADDITIVE, donc le
# répertoire grossit à chaque version.
#
# Usage : deploy/prune-static.sh [--dry-run] [--yes]
#   --dry-run  affiche ce qui serait supprimé (nombre, taille, exemples) sans rien supprimer
#   --yes      ne demande pas de confirmation
#
# Jamais touchés : images/avatars/ (avatars des utilisateurs), les fichiers aux noms non hachés, staticfiles.json.
# Le tri est fait par deploy/prune-static.py, exécuté dans l'image courante (UID 10001, propriétaire des fichiers :
# l'utilisateur de déploiement ne pourrait pas les supprimer lui-même). Sans image précédente enregistrée, seul le
# manifeste courant est pris en compte ; si l'image précédente est enregistrée mais a disparu, le script s'arrête.
# Réglages (deploy/.env ou environnement) : LEXPAGE_STATIC_DIR, LEXPAGE_STATE_DIR.
set -euo pipefail

SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"

log() { printf '%s\n' "$*" >&2; }
die() { log "Erreur : $*"; exit 1; }

DRY_RUN=0
YES=0
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY_RUN=1 ;;
    --yes|-y) YES=1 ;;
    -h|--help) sed -n '2,/^set -euo/p' "$SELF" | sed -e '$d' -e 's/^# \{0,1\}//'; exit 0 ;;
    *) die "option inconnue : $1 (voir --help)" ;;
  esac
  shift
done

if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

STATE_DIR="${LEXPAGE_STATE_DIR:-.}"
CURRENT_FILE="${STATE_DIR}/.current-image"
PREVIOUS_FILE="${STATE_DIR}/.previous-image"
STATIC_DIR="${LEXPAGE_STATIC_DIR:-./static_pub}"

command -v docker >/dev/null || die "docker est introuvable."
[ -d "$STATIC_DIR" ] || die "répertoire des statiques introuvable : $STATIC_DIR"
STATIC_DIR="$(cd "$STATIC_DIR" && pwd)"
[ -f "$CURRENT_FILE" ] || die "aucune image courante enregistrée (${CURRENT_FILE}) : lancer d'abord deploy/update.sh."
CURRENT_IMAGE="$(cut -d' ' -f1 "$CURRENT_FILE")"
docker image inspect "$CURRENT_IMAGE" >/dev/null 2>&1 || die "l'image courante ${CURRENT_IMAGE} n'existe plus localement."

PREVIOUS_MANIFEST='{"paths": {}}'
if [ -f "$PREVIOUS_FILE" ]; then
  PREVIOUS_IMAGE="$(cut -d' ' -f1 "$PREVIOUS_FILE")"
  docker image inspect "$PREVIOUS_IMAGE" >/dev/null 2>&1 \
    || die "l'image précédente ${PREVIOUS_IMAGE} n'existe plus : ses statiques ne peuvent pas être préservées, rien n'est supprimé."
  PREVIOUS_MANIFEST="$(docker run --rm "$PREVIOUS_IMAGE" cat /app/app/static_pub/staticfiles.json)"
  echo "Images conservées : ${CURRENT_IMAGE} (courante) et ${PREVIOUS_IMAGE} (précédente)"
else
  echo "Image conservée : ${CURRENT_IMAGE} (courante ; aucune image précédente enregistrée)"
fi
echo "Répertoire des statiques : ${STATIC_DIR}"

prune() { # [--dry-run]
  printf '%s' "$PREVIOUS_MANIFEST" | docker run --rm -i -v "${STATIC_DIR}:/static:z" "$CURRENT_IMAGE" \
    python -I -c "$(cat "$HERE/prune-static.py")" /static \
    --manifest /app/app/static_pub/staticfiles.json --manifest - "$@"
}

prune --dry-run
if [ "$DRY_RUN" = 1 ]; then exit 0; fi
if [ "$YES" != 1 ]; then
  [ -t 0 ] || die "entrée non interactive : relancer avec --yes pour confirmer."
  read -r -p "Supprimer ces fichiers ? [o/N] " answer
  case "$answer" in o|O|oui|OUI|y|Y) ;; *) die "abandon, rien n'a été supprimé." ;; esac
fi
prune
