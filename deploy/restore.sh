#!/usr/bin/env bash
# Restauration de Lexpage dans une base NEUVE : dump PostgreSQL (pg_dump -Fc) et, en option, archive des avatars.
# Version scriptée de « Restaurer une sauvegarde > Dans une base neuve » (deploy/docs/DEPLOIEMENT.md), utilisée pour la
# bascule depuis l'ancien serveur (runbook, sections 4.1 et 4.2) et pour repartir d'une sauvegarde de backups/.
#
# Usage : deploy/restore.sh [--replace] [--avatars ARCHIVE [--strip N]] DUMP
#   DUMP        archive pg_dump au format custom (dump de l'ancien site, ou backups/lexpage-<horodatage>.dump)
#   --replace   supprime le volume PostgreSQL s'il existe déjà (sans cette option, le script s'arrête sans rien
#               modifier) ; ne l'utiliser qu'avec une sauvegarde lisible conservée ailleurs
#   --avatars   archive tar.gz des avatars, extraite dans LEXPAGE_STATIC_DIR/images/avatars (propriétaire UID 10001)
#   --strip N   niveaux de répertoires à retirer à l'extraction (défaut : déduit de l'archive, pour que les fichiers
#               les moins profonds arrivent directement dans images/avatars)
#
# Étapes : arrêt des services, volume neuf, démarrage de db (base et rôle créés d'après lexpage.env), pg_restore dans le
# conteneur (schéma public et plpgsql retirés de la liste : ils existent déjà dans une base neuve, ce qui permet
# d'arrêter à la première vraie erreur), comptages, avatars. Ensuite : deploy/update.sh, puis deploy/check.sh.
#
# Lancé par l'utilisateur du serveur (membre du groupe docker), sans sudo : les avatars sont extraits par un conteneur
# de l'image PostgreSQL, qui leur donne l'UID 10001 et l'étiquette SELinux partagée (:z). Le script n'affiche aucune
# donnée de la base : seulement des durées et des comptages.
set -euo pipefail

SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"

log() { printf '%s\n' "$*" >&2; }
die() { log "Erreur : $*"; exit 1; }

REPLACE=0
AVATARS=""
STRIP=""
DUMP=""
while [ $# -gt 0 ]; do
  case "$1" in
    --replace) REPLACE=1 ;;
    --avatars) AVATARS="${2:?--avatars attend une archive}"; shift ;;
    --strip) STRIP="${2:?--strip attend un nombre}"; shift ;;
    -h|--help) sed -n '2,/^set -euo/p' "$SELF" | sed -e '$d' -e 's/^# \{0,1\}//' >&2; exit 0 ;;
    -*) die "option inconnue : $1 (voir --help)" ;;
    *) [ -z "$DUMP" ] || die "un seul dump attendu (voir --help)"; DUMP="$1" ;;
  esac
  shift
done
[ -n "$DUMP" ] || die "dump manquant (voir --help)"
case "$STRIP" in ''|*[!0-9]*) [ -z "$STRIP" ] || die "--strip attend un entier positif" ;; esac
# Chemins absolus, avant de changer de répertoire.
DUMP="$(realpath -e "$DUMP")" || die "dump introuvable"
[ -r "$DUMP" ] || die "dump illisible : $DUMP"
if [ -n "$AVATARS" ]; then
  AVATARS="$(realpath -e "$AVATARS")" || die "archive des avatars introuvable"
  [ -r "$AVATARS" ] || die "archive des avatars illisible : $AVATARS"
fi

cd "$(dirname "$SELF")"

# Réglages facultatifs du serveur (LEXPAGE_ENV_FILE, LEXPAGE_STATIC_DIR, LEXPAGE_PG_VOLUME...), hors dépôt.
if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

ENV_FILE="${LEXPAGE_ENV_FILE:-./lexpage.env}"
STATE_DIR="${LEXPAGE_STATE_DIR:-.}"
STATIC_DIR="${LEXPAGE_STATIC_DIR:-./static_pub}"
PG_VOLUME="${LEXPAGE_PG_VOLUME:-lexpage_pgdata}"
PG_IMAGE="${LEXPAGE_PG_IMAGE:-docker.io/library/postgres:19}"
AVATARS_DIR="${STATIC_DIR}/images/avatars"

[ -r "$ENV_FILE" ] || die "fichier d'environnement introuvable : $ENV_FILE"
command -v docker >/dev/null || die "docker est introuvable"
docker compose version >/dev/null 2>&1 || die "le plugin « docker compose » est introuvable"
if [ -n "$AVATARS" ]; then
  [ -d "$AVATARS_DIR" ] || die "répertoire des avatars introuvable : $AVATARS_DIR (voir deploy/docs/DEPLOIEMENT.md)"
fi

# Variables d'interpolation de compose.prod.yaml. LEXPAGE_IMAGE : image courante si une version est déployée, sinon
# valeur factice (le service db ne s'en sert pas).
export LEXPAGE_ENV_FILE="$ENV_FILE"
LEXPAGE_IMAGE="$(cut -d' ' -f1 "${STATE_DIR}/.current-image" 2>/dev/null || true)"
export LEXPAGE_IMAGE="${LEXPAGE_IMAGE:-lexpage:aucune}"
compose() { docker compose -f compose.prod.yaml "$@"; }

# Garde-fou, avant toute modification.
VOLUME_EXISTS=0
docker volume inspect "$PG_VOLUME" >/dev/null 2>&1 && VOLUME_EXISTS=1
if [ "$VOLUME_EXISTS" = 1 ] && [ "$REPLACE" != 1 ]; then
  die "le volume $PG_VOLUME existe déjà ; rien n'a été modifié. Pour le remplacer : --replace (après avoir" \
    "vérifié qu'une sauvegarde lisible existe ailleurs)."
fi

log "==> Volume $PG_VOLUME neuf"
compose down
if [ "$VOLUME_EXISTS" = 1 ]; then
  docker volume rm "$PG_VOLUME" >/dev/null
  log "Ancien volume supprimé."
fi
docker volume create "$PG_VOLUME" >/dev/null

log "==> Démarrage de db (base et rôle créés d'après lexpage.env)"
compose up -d --wait db

log "==> Restauration"
start=$(date +%s)
# Copie par l'entrée standard : seul le script lit le fichier, aucun chemin de l'hôte n'est monté dans le conteneur.
compose exec -T db sh -c 'cat > /tmp/restore.dump' < "$DUMP"
compose exec -T db sh -c '
  pg_restore --list /tmp/restore.dump | grep -v -E " SCHEMA - public |EXTENSION - plpgsql|COMMENT - EXTENSION plpgsql" > /tmp/restore.list &&
  pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-acl --exit-on-error -L /tmp/restore.list /tmp/restore.dump' \
  || { compose exec -T db rm -f /tmp/restore.dump /tmp/restore.list; die "échec de pg_restore (voir le message ci-dessus)."; }
compose exec -T db rm -f /tmp/restore.dump /tmp/restore.list
log "Durée de la restauration : $(( $(date +%s) - start )) s"

log "==> Comptages (à comparer avec la source)"
compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -c "
  SELECT '\''tables : '\'' || count(*) FROM information_schema.tables WHERE table_schema = '\''public'\'';
  SELECT '\''utilisateurs : '\'' || count(*) FROM auth_user;"' >&2 || log "(comptages indisponibles)"

if [ -n "$AVATARS" ]; then
  log "==> Avatars"
  if [ -z "$STRIP" ]; then
    STRIP="$(tar tzf "$AVATARS" | grep -v '/$' | awk -F/ 'NR == 1 || NF < m { m = NF } END { print m - 1 }')"
  fi
  log "Niveaux retirés : $STRIP"
  docker run --rm -i -v "$(realpath "$AVATARS_DIR"):/avatars:z" --entrypoint sh "$PG_IMAGE" \
    -c "tar xzf - -C /avatars --no-same-owner --strip-components=$STRIP && chown -R 10001:10001 /avatars" < "$AVATARS"
  log "Fichiers d'avatars : $(find "$AVATARS_DIR" -type f | wc -l)"
fi

log "Restauration terminée. Ensuite : deploy/update.sh, puis deploy/check.sh."
