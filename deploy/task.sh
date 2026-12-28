#!/usr/bin/env bash
# Lance une commande de gestion Django dans l'image COURANTE (celle de .current-image, écrite par deploy/update.sh),
# dans un conteneur jetable du service web. Utilisé par les timers systemd des tâches planifiées
# (deploy/systemd/lexpage@.service), et utilisable à la main.
#
# Usage : deploy/task.sh COMMANDE [ARGUMENTS...]
#   exemples : deploy/task.sh clean
#              deploy/task.sh send_by_mail
#              deploy/task.sh publish_next_post
#              deploy/task.sh aldp_notify
#
# Le conteneur rejoint les services db et redis déjà démarrés (--no-deps : ils tournent en permanence, avec
# `restart: unless-stopped`). Code de sortie : celui de la commande.
# Réglages facultatifs (deploy/.env ou environnement) : LEXPAGE_ENV_FILE, LEXPAGE_STATE_DIR.
set -euo pipefail

SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
cd "$(dirname "${BASH_SOURCE[0]}")"

log() { printf '%s\n' "$*" >&2; }
die() { log "Erreur : $*"; exit 1; }

case "${1:-}" in
  -h|--help) sed -n '2,/^set -euo/p' "$SELF" | sed -e '$d' -e 's/^# \{0,1\}//'; exit 0 ;;
  '') sed -n '2,/^set -euo/p' "$SELF" | sed -e '$d' -e 's/^# \{0,1\}//' >&2; exit 2 ;;
  -*) die "option inconnue : $1 (voir --help)" ;;
esac

# Réglages facultatifs du serveur, hors dépôt (lus aussi automatiquement par docker compose).
if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

ENV_FILE="${LEXPAGE_ENV_FILE:-./lexpage.env}"
CURRENT_FILE="${LEXPAGE_STATE_DIR:-.}/.current-image"   # contenu : <image> <commit> <version>

[ -r "$ENV_FILE" ] || die "fichier d'environnement introuvable : $ENV_FILE"
[ -r "$CURRENT_FILE" ] || die "$CURRENT_FILE introuvable : aucune version déployée (lancer d'abord deploy/update.sh)."
IMAGE="$(cut -d' ' -f1 "$CURRENT_FILE")"
[ -n "$IMAGE" ] || die "$CURRENT_FILE est vide."

export LEXPAGE_ENV_FILE="$ENV_FILE"
export LEXPAGE_IMAGE="$IMAGE"
exec docker compose -f compose.prod.yaml run --rm -T --no-deps web python manage.py "$@"
