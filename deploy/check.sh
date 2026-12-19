#!/usr/bin/env bash
# Diagnostic de PostgreSQL (service db) et de l'accès de l'application, à lancer à la main (après l'installation, après
# un redémarrage du serveur, ou quand une sauvegarde ou une mise à jour échoue).
#
# Usage : deploy/check.sh [--image IMAGE]
#   --image  image de l'application utilisée pour le test « application » (défaut : l'image courante de .current-image ;
#            sans image, ce test est ignoré, par exemple avant le premier déploiement)
#
# Vérifie, en une fois et sans rien modifier :
#   1. le service db : conteneur démarré et healthcheck, version du serveur ;
#   2. la base : rôle et base de lexpage.env, encodage UTF8, mot de passe stocké en SCRAM, taille ;
#   3. le port 5432 n'est PAS publié sur l'hôte (seuls les conteneurs du compose joignent PostgreSQL) ;
#   4. Redis répond ;
#   5. la connexion de l'APPLICATION : `manage.py check --database default` puis une connexion Django, dans l'image.
# Chaque ligne est préfixée [ OK ], [AVERT.], [ÉCHEC] ou [INFO]. Code de sortie : 1 s'il y a au moins un échec.
# Réglages facultatifs (deploy/.env ou environnement) : LEXPAGE_ENV_FILE, LEXPAGE_STATE_DIR.
set -uo pipefail

SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
cd "$(dirname "${BASH_SOURCE[0]}")" || exit 1

IMAGE_ARG=""
while [ $# -gt 0 ]; do
  case "$1" in
    --image) IMAGE_ARG="${2:?--image attend une image}"; shift ;;
    -h|--help) sed -n '2,/^set -uo/p' "$SELF" | sed -e '$d' -e 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Option inconnue : $1 (voir --help)" >&2; exit 2 ;;
  esac
  shift
done

if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

FAILURES=0
ok() { printf '[ OK ] %s\n' "$*"; }
info() { printf '[INFO] %s\n' "$*"; }
warn() { printf '[AVERT.] %s\n' "$*"; }
fail() { printf '[ÉCHEC] %s\n' "$*"; FAILURES=$((FAILURES + 1)); }
# Indente une sortie en retirant les lignes de progression de docker compose.
indent() { grep -v -E '^ *(Network|Container|Volume) ' | sed 's/^/         /'; }

ENV_FILE="${LEXPAGE_ENV_FILE:-./lexpage.env}"
STATE_DIR="${LEXPAGE_STATE_DIR:-.}"

# --- Prérequis ------------------------------------------------------------------------------------------------------
command -v docker >/dev/null 2>&1 || { fail "docker est introuvable."; exit 1; }
docker compose version >/dev/null 2>&1 || { fail "le plugin « docker compose » est introuvable."; exit 1; }
docker info >/dev/null 2>&1 || { fail "le démon Docker est inaccessible (utilisateur absent du groupe docker, ou Docker arrêté ?)."; exit 1; }
[ -r "$ENV_FILE" ] || { fail "fichier d'environnement introuvable : $ENV_FILE (voir deploy/docs/DEPLOIEMENT.md)."; exit 1; }
ok "Docker et docker compose disponibles, ${ENV_FILE} lisible."

IMAGE=""
if [ -n "$IMAGE_ARG" ]; then
  IMAGE="$IMAGE_ARG"
elif [ -f "${STATE_DIR}/.current-image" ]; then
  IMAGE="$(cut -d' ' -f1 "${STATE_DIR}/.current-image")"
fi

export LEXPAGE_ENV_FILE="$ENV_FILE"
# compose exige LEXPAGE_IMAGE pour tout le fichier : valeur factice tant qu'aucune image n'est connue.
compose() { LEXPAGE_IMAGE="${IMAGE:-lexpage:check-unused}" docker compose -f compose.prod.yaml "$@"; }
# psql dans le conteneur db, par le socket local, sur la base et avec le rôle de lexpage.env.
db_sql() { compose exec -T db sh -c 'exec psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -XAt -v ON_ERROR_STOP=1' 2>&1; }

# --- 1. Service db --------------------------------------------------------------------------------------------------
DB_UP=0
echo
echo "1. Service db (PostgreSQL)"
container="$(compose ps -q db 2>/dev/null)"
if [ -z "$container" ]; then
  fail "le service db n'existe pas : « docker compose -f deploy/compose.prod.yaml up -d db » (ou deploy/update.sh)."
else
  health="$(docker inspect -f '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}' "$container")"
  case "$health" in
    "running healthy")
      ok "conteneur démarré et en bonne santé ($(docker inspect -f '{{.Config.Image}}' "$container"))."
      DB_UP=1 ;;
    running*)
      warn "conteneur démarré, healthcheck : ${health#running } (démarrage en cours ?)."
      DB_UP=1 ;;
    *)
      fail "conteneur dans l'état « ${health} » : voir « docker compose -f deploy/compose.prod.yaml logs db »." ;;
  esac
fi

# --- 2. Base ----------------------------------------------------------------------------------------------------------
echo
echo "2. Base de données"
if [ "$DB_UP" != 1 ]; then
  warn "non vérifié : le service db ne tourne pas (contrôle 1)."
else
  result="$(db_sql <<'SQL'
SELECT current_setting('server_version') || '|' || current_user || '|' || current_database() || '|'
  || pg_encoding_to_char(encoding) || '|' || coalesce(left(rolpassword, 14), '-') || '|'
  || pg_size_pretty(pg_database_size(current_database()))
FROM pg_database, pg_authid WHERE datname = current_database() AND rolname = current_user;
SQL
)"
  status=$?
  if [ "$status" -ne 0 ]; then
    fail "requête impossible avec POSTGRES_USER et POSTGRES_DB de ${ENV_FILE} :"
    printf '%s\n' "$result" | indent
    info "La base et le rôle sont créés au PREMIER démarrage du volume : changer POSTGRES_USER ou POSTGRES_DB ensuite ne les crée pas."
  else
    IFS='|' read -r version role database encoding password size <<< "$result"
    ok "PostgreSQL ${version}, base « ${database} » (${size}), rôle « ${role} »."
    [ "$encoding" = "UTF8" ] && ok "encodage UTF8." || fail "encodage ${encoding} (UTF8 attendu)."
    [ "$password" = 'SCRAM-SHA-256$' ] && ok "mot de passe du rôle stocké en SCRAM-SHA-256." \
      || fail "mot de passe du rôle non stocké en SCRAM (${password})."
  fi
fi

# --- 3. Port non publié -----------------------------------------------------------------------------------------------
echo
echo "3. Exposition de PostgreSQL"
if [ -z "$container" ]; then
  warn "non vérifié : le service db n'existe pas (contrôle 1)."
elif [ -n "$(docker port "$container" 2>/dev/null)" ]; then
  fail "le conteneur db publie un port sur l'hôte ($(docker port "$container" | tr '\n' ' ')) : compose.prod.yaml n'en publie aucun."
else
  ok "aucun port publié : seuls les conteneurs du compose joignent PostgreSQL."
fi

# --- 4. Redis ---------------------------------------------------------------------------------------------------------
echo
echo "4. Redis"
pong="$(compose exec -T redis redis-cli ping 2>&1 | tr -d '\r')"
if [ "$pong" = "PONG" ]; then
  ok "Redis répond."
else
  fail "Redis ne répond pas :"
  printf '%s\n' "$pong" | indent
fi

# --- 5. Connexion de l'application ------------------------------------------------------------------------------------
echo
echo "5. Connexion de l'application (image ${IMAGE:-aucune})"
if [ -z "$IMAGE" ]; then
  warn "aucune image déployée (.current-image absent) : test ignoré. Avant le premier déploiement, relancer avec --image <image construite>."
elif ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  fail "l'image ${IMAGE} n'existe pas localement."
else
  result="$(compose run --rm -T --no-deps web python manage.py check --database default 2>&1)"
  status=$?
  if [ "$status" -ne 0 ]; then
    fail "« manage.py check --database default » a échoué dans l'application :"
    printf '%s\n' "$result" | tail -n 15 | indent
    info "Vérifier POSTGRES_HOST=db et POSTGRES_PASSWORD dans ${ENV_FILE} (le mot de passe du rôle est fixé à la création du volume)."
  else
    result="$(compose run --rm -T --no-deps web python manage.py shell -c \
      'from django.db import connection; connection.ensure_connection(); print("connexion Django OK")' 2>&1)"
    status=$?
    if [ "$status" -eq 0 ] && printf '%s' "$result" | grep -q 'connexion Django OK'; then
      ok "l'application (conteneur web) se connecte à PostgreSQL."
    else
      fail "l'application ne peut pas se connecter à PostgreSQL :"
      printf '%s\n' "$result" | tail -n 15 | indent
      info "Vérifier POSTGRES_HOST=db et POSTGRES_PASSWORD dans ${ENV_FILE} (le mot de passe du rôle est fixé à la création du volume)."
    fi
  fi
fi

echo
if [ "$FAILURES" -eq 0 ]; then
  echo "Aucun échec. Les avertissements (s'il y en a) sont à lire ci-dessus."
  exit 0
fi
echo "${FAILURES} échec(s) : voir les lignes [ÉCHEC] ci-dessus et deploy/docs/DEPLOIEMENT.md."
exit 1
