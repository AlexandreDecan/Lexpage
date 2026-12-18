#!/usr/bin/env bash
# Développement local : PostgreSQL 19 et Redis en conteneurs (compose.yaml), Django sur la machine.
#
# Usage : scripts/dev.sh COMMANDE [arguments]
#   setup              installe les dépendances (uv sync --python 3.14, npm ci) et construit le frontend
#   up                 démarre PostgreSQL et Redis et attend qu'ils soient prêts (sans effet s'ils tournent déjà)
#   init               migrate, loaddata devel et createsuperuser (première utilisation)
#   run [args]         serveur de développement sur http://localhost:8000 (manage.py runserver)
#   test [args]        tests unitaires, avec les réglages de la CI (settings_dev, fichiers minifiés)
#   selenium [args]    tests Selenium dans Firefox sans interface (settings_dev, fichiers minifiés et collectés ;
#                      DJANGO_MINIFY=0 pour servir directement les fichiers sources)
#   manage args...     n'importe quelle commande manage.py (settings_dev)
#   psql               console psql sur la base de développement
#   down               arrête les conteneurs (les données sont conservées)
#   reset [--yes]      arrête les conteneurs et SUPPRIME la base de développement (confirmation demandée)
#
# run, test, selenium, init et manage démarrent les services si besoin. Le moteur de conteneurs est
# « docker compose », à défaut « podman compose », ou « uvx podman-compose » si Podman est installé sans fournisseur
# compose ; LEXPAGE_COMPOSE permet d'en imposer un autre.
set -euo pipefail

SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
ROOT="$(cd "$(dirname "$SELF")/.." && pwd)"
cd "$ROOT"

usage() { sed -n '2,/^set -euo/p' "$SELF" | sed -e '$d' -e 's/^# \{0,1\}//'; }
die() { printf 'Erreur : %s\n' "$*" >&2; exit 1; }

compose() {
  local engine="${LEXPAGE_COMPOSE:-}"
  if [ -z "$engine" ]; then
    if docker compose version >/dev/null 2>&1; then
      engine="docker compose"
    elif podman compose version >/dev/null 2>&1; then
      engine="podman compose"
    elif command -v podman >/dev/null && command -v uvx >/dev/null; then
      # Podman sans fournisseur compose installé : podman-compose est lancé par uv, sans installation.
      engine="uvx podman-compose"
    else
      die "ni « docker compose » ni « podman compose » n'est disponible."
    fi
  fi
  # shellcheck disable=SC2086
  $engine -f "$ROOT/compose.yaml" "$@"
}

manage() { uv run python app/manage.py "$@"; }

up() {
  compose up -d db redis >/dev/null
  for _ in $(seq 1 60); do
    if compose exec -T db pg_isready -q -h 127.0.0.1 -U postgres -d appdb 2>/dev/null \
      && [ "$(compose exec -T redis redis-cli ping 2>/dev/null | tr -d '\r')" = "PONG" ]; then
      return 0
    fi
    sleep 1
  done
  compose logs --tail 30 db redis >&2 || true
  die "PostgreSQL ou Redis ne répond pas après 60 s."
}

need_frontend() {
  [ -s app/commons/static/css/style.css ] && [ -s app/commons/static/js/nunjucks.templates.js ] \
    || die "ressources frontend absentes : lancer « scripts/dev.sh setup » (ou « npm ci && npm run build »)."
}

command="${1:-}"
[ $# -eq 0 ] || shift
case "$command" in
  setup)
    command -v uv >/dev/null || die "uv est introuvable (https://docs.astral.sh/uv/)."
    command -v npm >/dev/null || die "npm est introuvable : installer Node.js 26."
    uv sync --python 3.14
    npm ci
    npm run build
    ;;
  up)
    up
    echo "PostgreSQL 19 (127.0.0.1:5432, base appdb) et Redis (127.0.0.1:6379) sont prêts."
    ;;
  init)
    up
    export DJANGO_SETTINGS_MODULE=settings_dev
    manage migrate
    manage loaddata devel
    manage createsuperuser
    ;;
  run)
    need_frontend
    up
    DJANGO_SETTINGS_MODULE=settings_dev manage runserver "$@"
    ;;
  test)
    need_frontend
    up
    DJANGO_SETTINGS_MODULE=settings_dev DJANGO_MINIFY=1 manage test "$@"
    ;;
  selenium)
    need_frontend
    up
    # Par défaut, comme la CI : fichiers minifiés et collectés (STATIC_ROOT), servis par le serveur de test.
    # DJANGO_MINIFY=0 : le serveur de test sert directement les fichiers sources, sans collectstatic.
    minify="${DJANGO_MINIFY:-1}"
    case "${minify,,}" in
      1|true|yes|on) DJANGO_SETTINGS_MODULE=settings_dev DJANGO_MINIFY=1 manage collectstatic --noinput -v 0 ;;
    esac
    # Firefox passe en mode sans interface dès que MOZ_HEADLESS est non vide, même « 0 » :
    # MOZ_HEADLESS=0 retire donc la variable pour afficher la fenêtre.
    if [ "${MOZ_HEADLESS:-1}" = 0 ]; then unset MOZ_HEADLESS; else export MOZ_HEADLESS=1; fi
    DJANGO_SETTINGS_MODULE=settings_dev DJANGO_MINIFY="$minify" \
      SELENIUM_WEBDRIVER=selenium.webdriver.firefox.webdriver.WebDriver \
      manage test -p 'tests_selenium*.py' "$@"
    ;;
  manage)
    [ $# -gt 0 ] || die "indiquer une commande manage.py, par exemple : scripts/dev.sh manage shell"
    up
    DJANGO_SETTINGS_MODULE=settings_dev manage "$@"
    ;;
  psql)
    up
    compose exec db psql -U postgres -d appdb
    ;;
  down)
    compose stop
    ;;
  reset)
    if [ "${1:-}" != "--yes" ]; then
      [ -t 0 ] || die "entrée non interactive : relancer avec « reset --yes »."
      read -r -p "Supprimer la base de développement (volume pgdata) ? [o/N] " answer
      case "$answer" in o|O|oui|OUI|y|Y) ;; *) die "abandon, rien n'a été supprimé." ;; esac
    fi
    compose down -v
    ;;
  -h|--help|help|"")
    usage
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac
