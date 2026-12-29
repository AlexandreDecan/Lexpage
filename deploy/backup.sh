#!/usr/bin/env bash
# Sauvegarde PostgreSQL de Lexpage (pg_dump au format custom, horodatée).
# Utilisé par deploy/update.sh avant chaque mise à jour, et réutilisable seul (par exemple depuis un
# timer systemd quotidien, voir deploy/docs/DEPLOIEMENT.md).
#
# Usage : deploy/backup.sh [--dir RÉPERTOIRE] [--keep N]
#   --dir   répertoire des sauvegardes (défaut : LEXPAGE_BACKUP_DIR ou ./backups, relatif à deploy/)
#   --keep  ne conserver que les N sauvegardes les plus récentes de ce répertoire (défaut : tout garder),
#           plus celle dont `update.sh --rollback --restore-db` a besoin (citée dans .previous-backup)
#
# pg_dump s'exécute DANS le conteneur du service `db` de compose.prod.yaml (`docker compose exec`), par le socket local :
# sa version est celle du serveur, aucun client PostgreSQL n'est requis sur l'hôte et aucun mot de passe ne circule (ni
# dans une ligne de commande, ni dans les journaux). La base et le rôle sont POSTGRES_DB et POSTGRES_USER de
# lexpage.env, lus dans l'environnement du conteneur. Le service `db` doit tourner (deploy/update.sh le démarre).
#
# Lancé seul (timer systemd), le script n'a pas LEXPAGE_IMAGE, que compose exige pour tout le fichier : une valeur
# factice est utilisée, le service db n'utilise pas l'image de l'application.
#
# Sortie : le chemin de la sauvegarde sur la sortie standard (les messages vont sur la sortie d'erreur).
set -euo pipefail

SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
cd "$(dirname "${BASH_SOURCE[0]}")"

log() { printf '%s\n' "$*" >&2; }
die() { log "Erreur : $*"; exit 1; }

BACKUP_DIR_ARG=""
KEEP=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dir) BACKUP_DIR_ARG="${2:?--dir attend un répertoire}"; shift ;;
    --keep) KEEP="${2:?--keep attend un nombre}"; shift ;;
    -h|--help) sed -n '2,/^set -euo/p' "$SELF" | sed -e '$d' -e 's/^# \{0,1\}//' >&2; exit 0 ;;
    *) die "option inconnue : $1 (voir --help)" ;;
  esac
  shift
done
case "$KEEP" in ''|*[!0-9]*) [ -z "$KEEP" ] || die "--keep attend un entier positif" ;; esac

# Réglages facultatifs du serveur (LEXPAGE_ENV_FILE, LEXPAGE_BACKUP_DIR), hors dépôt.
if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

ENV_FILE="${LEXPAGE_ENV_FILE:-./lexpage.env}"
BACKUP_DIR="${BACKUP_DIR_ARG:-${LEXPAGE_BACKUP_DIR:-./backups}}"

[ -r "$ENV_FILE" ] || die "fichier d'environnement introuvable : $ENV_FILE"
command -v docker >/dev/null || die "docker est introuvable"
docker compose version >/dev/null 2>&1 || die "le plugin « docker compose » est introuvable"

# Variables d'interpolation de compose.prod.yaml. LEXPAGE_IMAGE : valeur factice si le script est lancé seul
# (update.sh ne l'exporte pas) ; le service db ne s'en sert pas.
export LEXPAGE_ENV_FILE="$ENV_FILE"
export LEXPAGE_IMAGE="${LEXPAGE_IMAGE:-lexpage:backup-unused}"
compose() { docker compose -f compose.prod.yaml "$@"; }

[ -n "$(compose ps --status running -q db 2>/dev/null)" ] \
  || die "le service db ne tourne pas (« docker compose -f deploy/compose.prod.yaml up -d db », ou deploy/update.sh)."

mkdir -p "$BACKUP_DIR"
FILE="${BACKUP_DIR}/lexpage-$(date -u +%Y%m%dT%H%M%SZ).dump"
PARTIAL="${FILE}.partial"

log "Sauvegarde PostgreSQL (pg_dump dans le conteneur du service db)"
# Le dump est écrit sur la sortie standard du conteneur, donc dans un fichier de l'hôte (droits 600). Les variables
# sont développées par le shell du conteneur (apostrophes) : ce sont celles de lexpage.env.
(
  umask 077
  compose exec -T db sh -c 'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' > "$PARTIAL"
) || {
  rm -f "$PARTIAL"
  log "Diagnostic : deploy/check.sh, et « docker compose -f deploy/compose.prod.yaml logs db »."
  die "échec de pg_dump."
}

# Contrôle que l'archive est lisible (un dump vide ou tronqué serait inutilisable).
if ! { [ -s "$PARTIAL" ] && compose exec -T db pg_restore --list < "$PARTIAL" > /dev/null; }; then
  rm -f "$PARTIAL"
  die "sauvegarde vide ou illisible."
fi
mv "$PARTIAL" "$FILE"
log "Sauvegarde écrite dans ${FILE} ($(du -h "$FILE" | cut -f1))"

if [ -n "$KEEP" ]; then
  # Rotation : supprime les sauvegardes les plus anciennes au-delà de N, sauf celle du retour arrière.
  PROTECTED="$(cut -d' ' -f2- "${LEXPAGE_STATE_DIR:-.}/.previous-backup" 2>/dev/null || true)"
  PROTECTED="${PROTECTED##*/}"
  find "$BACKUP_DIR" -maxdepth 1 -name 'lexpage-*.dump' ! -name "$PROTECTED" -printf '%T@ %p\n' \
    | sort -rn | tail -n "+$((KEEP + 1))" | cut -d' ' -f2- | xargs -r rm -f --
fi

printf '%s\n' "$FILE"
