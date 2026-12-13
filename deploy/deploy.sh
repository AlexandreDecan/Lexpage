#!/usr/bin/env bash
# Exécuté SUR LE SERVEUR par le workflow deploy.yml (via SSH) ou à la main (rollback).
# Usage : deploy.sh <image-complète>   ex. ghcr.io/alexandredecan/lexpage:v1.2.3
#
# Prérequis : docker compose, pg_dump et curl sur le serveur ; fichier d'environnement
# (lexpage.env) présent dans ce répertoire et hors du dépôt Git.
set -euo pipefail

IMAGE="${1:?usage: $0 <image-complète>}"
cd "$(dirname "$0")"

# Réglages facultatifs du serveur (LEXPAGE_PORT, LEXPAGE_STATIC_DIR, ...), hors dépôt.
if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

COMPOSE=(docker compose -f compose.prod.yaml)
ENV_FILE="${LEXPAGE_ENV_FILE:-./lexpage.env}"
STATE_FILE=".current-image"
BACKUP_DIR="${LEXPAGE_BACKUP_DIR:-./backups}"
export LEXPAGE_ENV_FILE="$ENV_FILE"
export LEXPAGE_PORT="${LEXPAGE_PORT:-8000}"

[ -r "$ENV_FILE" ] || { echo "Fichier d'environnement introuvable : $ENV_FILE" >&2; exit 1; }

# Lecture des seules variables nécessaires au script (jamais affichées).
read_var() { sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1 | sed -e "s/^['\"]//" -e "s/['\"]$//"; }
SITE_HOST="$(read_var DJANGO_ALLOWED_HOSTS | cut -d, -f1 | tr -d ' ')"
[ -n "$SITE_HOST" ] || { echo "DJANGO_ALLOWED_HOSTS manque dans $ENV_FILE" >&2; exit 1; }

PREVIOUS_IMAGE=""
[ -f "$STATE_FILE" ] && PREVIOUS_IMAGE="$(cat "$STATE_FILE")"

smoke_test() {
  local url="http://127.0.0.1:${LEXPAGE_PORT}"
  local code hashed
  for _ in $(seq 1 60); do
    code="$(curl -s -o /dev/null -w '%{http_code}' -H "Host: ${SITE_HOST}" "${url}/" || true)"
    [ "$code" = "200" ] && break
    sleep 2
  done
  echo "GET / -> ${code}"
  [ "$code" = "200" ] || return 1

  code="$(curl -s -o /dev/null -w '%{http_code}' -H "Host: ${SITE_HOST}" "${url}/posts/archives/$(date +%Y/%m)/" || true)"
  echo "GET page de blog -> ${code}"
  [ "$code" = "200" ] || return 1

  # Statique haché : présent dans le répertoire servi par le reverse proxy.
  hashed="$("${COMPOSE[@]}" exec -T web python -c \
    "import json; print(json.load(open('/app/app/static_pub/staticfiles.json'))['paths']['css/style.css'])")"
  static_dir="${LEXPAGE_STATIC_DIR:-./static_pub}"
  [ -s "${static_dir}/${hashed}" ] || { echo "Statique haché absent : ${static_dir}/${hashed}" >&2; return 1; }
  echo "Statique haché présent : ${hashed}"
}

rollback() {
  echo "ÉCHEC du déploiement." >&2
  if [ -n "$PREVIOUS_IMAGE" ]; then
    echo "Retour à ${PREVIOUS_IMAGE}" >&2
    LEXPAGE_IMAGE="$PREVIOUS_IMAGE" "${COMPOSE[@]}" up -d --remove-orphans || true
    echo "Attention : si des migrations ont été appliquées, restaurer au besoin la sauvegarde ${BACKUP_FILE:-?}" >&2
  fi
  exit 1
}

export LEXPAGE_IMAGE="$IMAGE"

echo "Récupération de l'image ${IMAGE}"
"${COMPOSE[@]}" pull web redis

echo "Sauvegarde PostgreSQL"
mkdir -p "$BACKUP_DIR"
BACKUP_FILE="${BACKUP_DIR}/lexpage-$(date -u +%Y%m%dT%H%M%SZ).dump"
(
  export PGHOST PGPORT PGUSER PGPASSWORD PGDATABASE
  PGHOST="$(read_var POSTGRES_HOST)"
  PGPORT="$(read_var POSTGRES_PORT)"
  PGUSER="$(read_var POSTGRES_USER)"
  PGPASSWORD="$(read_var POSTGRES_PASSWORD)"
  PGDATABASE="$(read_var POSTGRES_DB)"
  umask 077
  pg_dump --format=custom --file "$BACKUP_FILE"
)
echo "Sauvegarde écrite dans ${BACKUP_FILE}"

echo "Migrations"
"${COMPOSE[@]}" run --rm --no-deps web python manage.py migrate --noinput || rollback

echo "Démarrage"
"${COMPOSE[@]}" up -d --remove-orphans || rollback

echo "Smoke test"
smoke_test || rollback

echo "$IMAGE" > "$STATE_FILE"
echo "Déploiement réussi : ${IMAGE}"
