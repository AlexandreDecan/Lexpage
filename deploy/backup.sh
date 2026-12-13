#!/usr/bin/env bash
# Sauvegarde PostgreSQL de Lexpage (pg_dump au format custom, horodatée).
# Utilisé par deploy/update.sh avant chaque mise à jour, et réutilisable seul (par exemple depuis un
# timer systemd quotidien, voir docs/DEPLOIEMENT.md).
#
# Usage : deploy/backup.sh [--dir RÉPERTOIRE] [--keep N]
#   --dir   répertoire des sauvegardes (défaut : LEXPAGE_BACKUP_DIR ou ./backups, relatif à deploy/)
#   --keep  ne conserver que les N sauvegardes les plus récentes de ce répertoire (défaut : tout garder)
#
# pg_dump s'exécute dans un conteneur postgres éphémère : aucun client PostgreSQL n'est requis sur
# l'hôte et la version de pg_dump est celle de l'image (LEXPAGE_PG_IMAGE, défaut postgres:19, dont la
# version majeure doit être >= celle du serveur). La connexion utilise POSTGRES_HOST/PORT/USER/PASSWORD/DB
# de lexpage.env, comme l'application ; POSTGRES_HOST=host.docker.internal est donc résolu dans le
# conteneur (--add-host), ce que l'hôte lui-même ne saurait pas faire.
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

# Réglages facultatifs du serveur (LEXPAGE_ENV_FILE, LEXPAGE_BACKUP_DIR, ...), hors dépôt.
if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

ENV_FILE="${LEXPAGE_ENV_FILE:-./lexpage.env}"
BACKUP_DIR="${BACKUP_DIR_ARG:-${LEXPAGE_BACKUP_DIR:-./backups}}"
PG_IMAGE="${LEXPAGE_PG_IMAGE:-postgres:19}"

[ -r "$ENV_FILE" ] || die "fichier d'environnement introuvable : $ENV_FILE"
command -v docker >/dev/null || die "docker est introuvable"

# Lecture des seules variables nécessaires (jamais affichées).
read_var() { sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1 | sed -e "s/^['\"]//" -e "s/['\"]$//"; }

mkdir -p "$BACKUP_DIR"
FILE="${BACKUP_DIR}/lexpage-$(date -u +%Y%m%dT%H%M%SZ).dump"
PARTIAL="${FILE}.partial"

log "Sauvegarde PostgreSQL (pg_dump dans ${PG_IMAGE})"
# Le dump est écrit sur la sortie standard du conteneur, donc dans un fichier de l'hôte (droits 600).
(
  export PGHOST PGPORT PGUSER PGPASSWORD PGDATABASE
  PGHOST="$(read_var POSTGRES_HOST)"
  PGPORT="$(read_var POSTGRES_PORT)"
  PGPORT="${PGPORT:-5432}"
  PGUSER="$(read_var POSTGRES_USER)"
  PGPASSWORD="$(read_var POSTGRES_PASSWORD)"
  PGDATABASE="$(read_var POSTGRES_DB)"
  umask 077
  docker run --rm --add-host host.docker.internal:host-gateway \
    -e PGHOST -e PGPORT -e PGUSER -e PGPASSWORD -e PGDATABASE \
    "$PG_IMAGE" pg_dump --format=custom > "$PARTIAL"
) || { rm -f "$PARTIAL"; die "échec de pg_dump."; }

# Contrôle que l'archive est lisible (un dump vide ou tronqué serait inutilisable).
if ! { [ -s "$PARTIAL" ] && docker run --rm -i "$PG_IMAGE" pg_restore --list < "$PARTIAL" > /dev/null; }; then
  rm -f "$PARTIAL"
  die "sauvegarde vide ou illisible."
fi
mv "$PARTIAL" "$FILE"
log "Sauvegarde écrite dans ${FILE} ($(du -h "$FILE" | cut -f1))"

if [ -n "$KEEP" ]; then
  # Rotation : supprime les sauvegardes les plus anciennes au-delà de N.
  find "$BACKUP_DIR" -maxdepth 1 -name 'lexpage-*.dump' -printf '%T@ %p\n' \
    | sort -rn | tail -n "+$((KEEP + 1))" | cut -d' ' -f2- | xargs -r rm -f --
fi

printf '%s\n' "$FILE"
