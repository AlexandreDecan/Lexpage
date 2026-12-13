#!/usr/bin/env bash
# Sauvegarde PostgreSQL de Lexpage (pg_dump au format custom, horodatée).
# Utilisé par deploy/update.sh avant chaque mise à jour, et réutilisable seul (par exemple depuis un
# timer systemd quotidien, voir docs/DEPLOIEMENT.md).
#
# Usage : deploy/backup.sh [--dir RÉPERTOIRE] [--keep N]
#   --dir   répertoire des sauvegardes (défaut : LEXPAGE_BACKUP_DIR ou ./backups, relatif à deploy/)
#   --keep  ne conserver que les N sauvegardes les plus récentes de ce répertoire (défaut : tout garder)
#
# pg_dump s'exécute dans un conteneur postgres éphémère : le service `pgtools` de compose.prod.yaml, lancé par
# `docker compose run`. Aucun client PostgreSQL n'est requis sur l'hôte et la version de pg_dump est celle de
# l'image (LEXPAGE_PG_IMAGE, défaut postgres:19, dont la version majeure doit être >= celle du serveur).
# La connexion utilise POSTGRES_HOST/PORT/USER/PASSWORD/DB de lexpage.env, comme l'application ;
# POSTGRES_HOST=host.docker.internal est résolu dans le conteneur (extra_hosts), ce que l'hôte ne saurait pas faire.
#
# POURQUOI PAR COMPOSE ET PAS PAR `docker run` : `docker run` utiliserait le pont par défaut (172.17.0.0/16), alors que
# pg_hba.conf et le pare-feu n'autorisent à joindre PostgreSQL que le sous-réseau FIXE du réseau compose
# (LEXPAGE_DOCKER_SUBNET, 172.30.249.0/24 par défaut). `compose run` rejoint ce réseau (et le crée au premier
# déploiement s'il n'existe pas encore).
#
# Lancé seul (timer systemd), le script n'a pas LEXPAGE_IMAGE, que compose exige pour tout le fichier : une valeur
# factice est utilisée, le service pgtools n'utilise pas l'image de l'application. Le mot de passe est transmis par
# variable d'environnement (PGPASSWORD, sans valeur dans la ligne de commande) : il n'apparaît pas dans les journaux.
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
docker compose version >/dev/null 2>&1 || die "le plugin « docker compose » est introuvable"

# Variables d'interpolation de compose.prod.yaml. LEXPAGE_IMAGE : valeur factice si le script est lancé seul
# (update.sh ne l'exporte pas) ; le service pgtools ne s'en sert pas.
export LEXPAGE_ENV_FILE="$ENV_FILE" LEXPAGE_PG_IMAGE="$PG_IMAGE"
export LEXPAGE_IMAGE="${LEXPAGE_IMAGE:-lexpage:backup-unused}"
pgtools() { docker compose -f compose.prod.yaml run --rm -T --no-deps pgtools "$@"; }

# Lecture des seules variables nécessaires (jamais affichées).
read_var() { sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1 | sed -e "s/^['\"]//" -e "s/['\"]$//"; }

mkdir -p "$BACKUP_DIR"
FILE="${BACKUP_DIR}/lexpage-$(date -u +%Y%m%dT%H%M%SZ).dump"
PARTIAL="${FILE}.partial"

log "Sauvegarde PostgreSQL (pg_dump dans ${PG_IMAGE}, par le réseau du compose)"
# Le dump est écrit sur la sortie standard du conteneur, donc dans un fichier de l'hôte (droits 600). Valeurs par
# défaut comme celles de l'application (settings_env) : base appdb, rôle postgres, port 5432.
(
  export PGHOST PGPORT PGUSER PGPASSWORD PGDATABASE
  # Un pare-feu qui ignore (DROP) le trafic ferait attendre indéfiniment : échec franc après 15 s.
  export PGCONNECT_TIMEOUT=15
  PGHOST="$(read_var POSTGRES_HOST)"
  PGHOST="${PGHOST:-localhost}"
  PGPORT="$(read_var POSTGRES_PORT)"
  PGPORT="${PGPORT:-5432}"
  PGUSER="$(read_var POSTGRES_USER)"
  PGUSER="${PGUSER:-postgres}"
  PGPASSWORD="$(read_var POSTGRES_PASSWORD)"
  PGDATABASE="$(read_var POSTGRES_DB)"
  PGDATABASE="${PGDATABASE:-appdb}"
  umask 077
  pgtools pg_dump --format=custom > "$PARTIAL"
) || {
  rm -f "$PARTIAL"
  log "Le conteneur pgtools n'a pas pu se connecter ou sauvegarder. Causes fréquentes : pg_hba.conf, pare-feu ou"
  log "listen_addresses de PostgreSQL ne couvrent pas le sous-réseau ${LEXPAGE_DOCKER_SUBNET:-172.30.249.0/24} du réseau"
  log "compose, ou mot de passe erroné. Diagnostic complet : deploy/check.sh."
  die "échec de pg_dump."
}

# Contrôle que l'archive est lisible (un dump vide ou tronqué serait inutilisable). pg_restore --list ne se connecte
# à rien : un conteneur sans réseau suffit.
if ! { [ -s "$PARTIAL" ] && docker run --rm -i --network none "$PG_IMAGE" pg_restore --list < "$PARTIAL" > /dev/null; }; then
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
