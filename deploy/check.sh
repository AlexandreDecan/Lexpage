#!/usr/bin/env bash
# Diagnostic de l'accès réseau à PostgreSQL, à lancer à la main (après l'installation du serveur, après un changement
# de pare-feu ou de pg_hba.conf, après un redémarrage, ou quand une sauvegarde ou une mise à jour échoue).
#
# Usage : deploy/check.sh [--image IMAGE]
#   --image  image de l'application utilisée pour le test « application » (défaut : l'image courante de .current-image ;
#            sans image, ce test est ignoré, par exemple avant le premier déploiement)
#
# Vérifie, en une fois et sans rien modifier :
#   1. la connexion de la SAUVEGARDE : service `pgtools` du compose, donc par le réseau du compose, comme backup.sh ;
#   2. le sous-réseau du réseau compose (celui que pg_hba.conf et le pare-feu doivent autoriser) ;
#   3. listen_addresses de PostgreSQL : doit inclure l'adresse du pont Docker (vers laquelle host.docker.internal pointe) ;
#   4. la connexion de l'APPLICATION : `manage.py check --database default` puis une connexion Django, dans l'image ;
#   5. l'ordre de démarrage : PostgreSQL doit démarrer APRÈS Docker (systemd), sinon l'adresse du pont n'existe pas encore.
# Chaque ligne est préfixée [ OK ], [AVERT.], [ÉCHEC] ou [INFO]. Code de sortie : 1 s'il y a au moins un échec.
# Réglages facultatifs (deploy/.env ou environnement) : LEXPAGE_ENV_FILE, LEXPAGE_STATE_DIR, LEXPAGE_PG_IMAGE,
# LEXPAGE_DOCKER_SUBNET.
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
indent() { grep -v -E '^ *(Network|Container) ' | sed 's/^/         /'; }

ENV_FILE="${LEXPAGE_ENV_FILE:-./lexpage.env}"
STATE_DIR="${LEXPAGE_STATE_DIR:-.}"
SUBNET="${LEXPAGE_DOCKER_SUBNET:-172.30.249.0/24}"
PROJECT="${COMPOSE_PROJECT_NAME:-lexpage}"

# --- Prérequis ------------------------------------------------------------------------------------------------------
command -v docker >/dev/null 2>&1 || { fail "docker est introuvable."; exit 1; }
docker compose version >/dev/null 2>&1 || { fail "le plugin « docker compose » est introuvable."; exit 1; }
docker info >/dev/null 2>&1 || { fail "le démon Docker est inaccessible (utilisateur absent du groupe docker, ou Docker arrêté ?)."; exit 1; }
[ -r "$ENV_FILE" ] || { fail "fichier d'environnement introuvable : $ENV_FILE (voir docs/DEPLOIEMENT.md)."; exit 1; }
ok "Docker et docker compose disponibles, ${ENV_FILE} lisible."

read_var() { sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1 | sed -e "s/^['\"]//" -e "s/['\"]$//"; }

IMAGE=""
if [ -n "$IMAGE_ARG" ]; then
  IMAGE="$IMAGE_ARG"
elif [ -f "${STATE_DIR}/.current-image" ]; then
  IMAGE="$(cut -d' ' -f1 "${STATE_DIR}/.current-image")"
fi

export LEXPAGE_ENV_FILE="$ENV_FILE" LEXPAGE_PG_IMAGE="${LEXPAGE_PG_IMAGE:-postgres:19}"
# compose exige LEXPAGE_IMAGE pour tout le fichier : valeur factice pour le seul service pgtools.
compose() { LEXPAGE_IMAGE="${IMAGE:-lexpage:check-unused}" docker compose -f compose.prod.yaml "$@"; }

PGHOST="$(read_var POSTGRES_HOST)"; PGHOST="${PGHOST:-localhost}"
PGPORT="$(read_var POSTGRES_PORT)"; PGPORT="${PGPORT:-5432}"
PGUSER="$(read_var POSTGRES_USER)"; PGUSER="${PGUSER:-postgres}"
PGPASSWORD="$(read_var POSTGRES_PASSWORD)"
PGDATABASE="$(read_var POSTGRES_DB)"; PGDATABASE="${PGDATABASE:-appdb}"
export PGHOST PGPORT PGUSER PGPASSWORD PGDATABASE PGCONNECT_TIMEOUT=10
pgtools() { compose run --rm -T --no-deps pgtools "$@"; }

# --- 1. Connexion de la sauvegarde (réseau du compose) ------------------------------------------------------------------
PG_REACHABLE=0
echo
echo "1. Connexion de la sauvegarde (service pgtools, réseau du compose)"
result="$(pgtools psql -X -Atc 'SELECT 1' 2>&1)"
status=$?
if [ "$status" -eq 0 ] && [ "$(printf '%s' "$result" | tail -n 1)" = "1" ]; then
  ok "pgtools se connecte à ${PGHOST}:${PGPORT} (base ${PGDATABASE}, rôle ${PGUSER}) : la sauvegarde fonctionnera."
  PG_REACHABLE=1
else
  fail "pgtools ne peut pas se connecter à ${PGHOST}:${PGPORT} (base ${PGDATABASE}, rôle ${PGUSER}) : la sauvegarde, donc update.sh, échouerait."
  printf '%s\n' "$result" | indent
  case "$result" in
    *"no pg_hba.conf entry"*)
      info "pg_hba.conf n'autorise pas ce client : ajouter « host ${PGDATABASE} ${PGUSER} ${SUBNET} scram-sha-256 » (puis recharger PostgreSQL)." ;;
    *"password authentication failed"*)
      info "Mot de passe ou rôle refusé : vérifier POSTGRES_USER et POSTGRES_PASSWORD dans ${ENV_FILE}, et le mot de passe du rôle (SCRAM)." ;;
    *"does not exist"*)
      info "La base ou le rôle n'existe pas : vérifier POSTGRES_DB et POSTGRES_USER (CREATE ROLE / CREATE DATABASE, docs/DEPLOIEMENT.md)." ;;
    *"could not translate host name"*|*"Name or service not known"*)
      info "Nom d'hôte non résolu : POSTGRES_HOST=host.docker.internal est résolu par extra_hosts (compose.prod.yaml) ; autre valeur ?" ;;
    *"timeout"*|*"timed out"*)
      info "Délai dépassé : le pare-feu (firewalld) ignore probablement le trafic de ${SUBNET} vers le port ${PGPORT} (docs/MISE_EN_PRODUCTION.md, 3.5)." ;;
    *)
      info "Connexion refusée : PostgreSQL arrêté, listen_addresses sans l'adresse du pont Docker (contrôle 3), ou pare-feu." ;;
  esac
fi

# --- 2. Sous-réseau du réseau compose -----------------------------------------------------------------------------------
echo
echo "2. Réseau du compose"
NETWORK="$(docker network ls --filter "label=com.docker.compose.project=${PROJECT}" --filter 'label=com.docker.compose.network=default' --format '{{.Name}}' | head -n 1)"
if [ -z "$NETWORK" ]; then
  warn "le réseau du compose (${PROJECT}_default) n'existe pas encore : il est créé par la première commande compose (voir contrôle 1)."
else
  got="$(docker network inspect "$NETWORK" --format '{{(index .IPAM.Config 0).Subnet}}')"
  if [ "$got" = "$SUBNET" ]; then
    ok "${NETWORK} : sous-réseau ${got}, celui à autoriser dans pg_hba.conf et le pare-feu."
  else
    fail "${NETWORK} : sous-réseau ${got} au lieu de ${SUBNET} (LEXPAGE_DOCKER_SUBNET) : le réseau a été créé avec un autre réglage ; « docker compose -f compose.prod.yaml down » puis relancer."
  fi
fi

# --- 3. listen_addresses ------------------------------------------------------------------------------------------------
echo
echo "3. listen_addresses de PostgreSQL"
BRIDGE_GW="$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}' 2>/dev/null)"
if [ "$PG_REACHABLE" != 1 ]; then
  warn "non vérifié : PostgreSQL n'est pas joignable (contrôle 1)."
else
  listen="$(pgtools psql -X -Atc 'SHOW listen_addresses' 2>/dev/null | tail -n 1)"
  case ",${listen// /}," in
    *",*,"*|*",0.0.0.0,"*|*",${BRIDGE_GW},"*)
      ok "listen_addresses = ${listen} : inclut l'adresse du pont Docker (${BRIDGE_GW})." ;;
    *)
      fail "listen_addresses = ${listen} ne contient pas l'adresse du pont Docker (${BRIDGE_GW}) : ajouter « listen_addresses = 'localhost,${BRIDGE_GW}' » dans postgresql.conf puis redémarrer PostgreSQL." ;;
  esac
  # Le test précédent est atteint par host.docker.internal ; si POSTGRES_HOST est autre, c'est cette adresse qui compte.
  [ "$PGHOST" = "host.docker.internal" ] || info "POSTGRES_HOST vaut ${PGHOST} (et non host.docker.internal) : adapter ce contrôle à cette adresse."
fi

# --- 4. Connexion de l'application --------------------------------------------------------------------------------------
echo
echo "4. Connexion de l'application (image ${IMAGE:-aucune})"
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
  else
    result="$(compose run --rm -T --no-deps web python manage.py shell -c \
      'from django.db import connection; connection.ensure_connection(); print("connexion Django OK")' 2>&1)"
    status=$?
    if [ "$status" -eq 0 ] && printf '%s' "$result" | grep -q 'connexion Django OK'; then
      ok "l'application (conteneur web, réseau du compose) se connecte à PostgreSQL."
    else
      fail "l'application ne peut pas se connecter à PostgreSQL :"
      printf '%s\n' "$result" | tail -n 15 | indent
    fi
  fi
fi

# --- 5. Ordre de démarrage : PostgreSQL après Docker --------------------------------------------------------------------
echo
echo "5. Ordre de démarrage (PostgreSQL après Docker)"
if ! command -v systemctl >/dev/null 2>&1 || [ ! -d /run/systemd/system ]; then
  warn "systemd indisponible sur cette machine : à vérifier à la main (PostgreSQL doit démarrer après docker.service)."
else
  unit="$(systemctl list-units 'postgresql*' --type=service --state=active --no-legend --plain 2>/dev/null | awk '{print $1}' | head -n 1)"
  if [ -z "$unit" ]; then
    warn "aucune unité systemd « postgresql* » active : PostgreSQL n'est pas géré par systemd ici (autre machine, conteneur) ; à vérifier là où il tourne."
  else
    after="$(systemctl show "$unit" --property=After --value 2>/dev/null)"
    case " $after " in
      *" docker.service "*)
        ok "${unit} démarre après docker.service." ;;
      *)
        warn "${unit} ne déclare pas « After=docker.service » : au démarrage de la machine, l'adresse du pont Docker peut ne pas exister encore et PostgreSQL ne pas y écouter. Corriger : « systemctl edit ${unit} » puis « [Unit] » / « After=docker.service »." ;;
    esac
    pg_time="$(systemctl show "$unit" --property=ActiveEnterTimestampMonotonic --value 2>/dev/null)"
    docker_time="$(systemctl show docker.service --property=ActiveEnterTimestampMonotonic --value 2>/dev/null)"
    if [ "${pg_time:-0}" -gt 0 ] 2>/dev/null && [ "${docker_time:-0}" -gt 0 ] 2>/dev/null; then
      if [ "$pg_time" -ge "$docker_time" ]; then
        ok "au dernier démarrage, ${unit} est devenu actif après docker.service."
      else
        warn "au dernier démarrage, ${unit} est devenu actif AVANT docker.service (ou l'un des deux a été relancé seul) : redémarrer PostgreSQL si le contrôle 3 échoue."
      fi
    fi
  fi
fi

echo
if [ "$FAILURES" -eq 0 ]; then
  echo "Aucun échec. Les avertissements (s'il y en a) sont à lire ci-dessus."
  exit 0
fi
echo "${FAILURES} échec(s) : voir les lignes [ÉCHEC] ci-dessus et docs/DEPLOIEMENT.md (« PostgreSQL sur l'hôte »)."
exit 1
