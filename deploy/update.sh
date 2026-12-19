#!/usr/bin/env bash
# Mise à jour manuelle de Lexpage sur le serveur, depuis un clone du dépôt.
#
# Procédure habituelle (voir deploy/docs/DEPLOIEMENT.md) :
#   cd /srv/lexpage/repo && git fetch --tags && git checkout v4.4.0 && deploy/update.sh
#
# Usage : deploy/update.sh [--yes] [--dry-run] [--skip-backup] [--rollback] [--allow-dirty]
#   --yes          ne demande pas de confirmation
#   --dry-run      effectue les vérifications, affiche ce qui serait fait, puis s'arrête sans rien modifier
#   --skip-backup  ne sauvegarde pas la base avant la mise à jour (DÉCONSEILLÉ)
#   --rollback     relance l'image précédente SANS la reconstruire (les migrations ne sont PAS annulées)
#   --allow-dirty  accepte un arbre Git modifié (répétitions seulement : la version déployée n'est plus
#                  celle d'un commit identifiable)
#
# Étapes : vérifications, démarrage de PostgreSQL (service db) et de Redis, sauvegarde pg_dump (deploy/backup.sh),
# construction de l'image locale lexpage:<commit>, migrations, démarrage (copie des statiques puis web), smoke test
# HTTP. Si le démarrage ou le smoke test échoue, l'image précédente est relancée automatiquement (sans reconstruction).
#
# Réglages facultatifs du serveur, dans deploy/.env ou dans l'environnement (voir deploy/docs/DEPLOIEMENT.md) :
# LEXPAGE_ENV_FILE, LEXPAGE_PORT, LEXPAGE_STATIC_DIR, LEXPAGE_MEDIA_DIR, LEXPAGE_BACKUP_DIR,
# LEXPAGE_PG_IMAGE, LEXPAGE_PG_VOLUME, LEXPAGE_STATE_DIR.
#
# Idempotent : relancer le script sur le même commit reconstruit (depuis le cache), rejoue des migrations
# déjà appliquées (sans effet) et redémarre proprement.
set -euo pipefail

SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
cd "$HERE"

log() { printf '%s\n' "$*" >&2; }
step() { printf '\n==> %s\n' "$*"; }
die() { log "Erreur : $*"; exit 1; }

YES=0
DRY_RUN=0
SKIP_BACKUP=0
ROLLBACK=0
ALLOW_DIRTY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --yes|-y) YES=1 ;;
    --dry-run) DRY_RUN=1 ;;
    --skip-backup) SKIP_BACKUP=1 ;;
    --rollback) ROLLBACK=1 ;;
    --allow-dirty) ALLOW_DIRTY=1 ;;
    -h|--help) sed -n '2,/^set -euo/p' "$SELF" | sed -e '$d' -e 's/^# \{0,1\}//'; exit 0 ;;
    *) log "Option inconnue : $1"; sed -n '2,/^set -euo/p' "$SELF" | sed -e '$d' -e 's/^# \{0,1\}//' >&2; exit 2 ;;
  esac
  shift
done

# Réglages facultatifs du serveur, hors dépôt (lus aussi automatiquement par docker compose).
if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

ENV_FILE="${LEXPAGE_ENV_FILE:-./lexpage.env}"
STATE_DIR="${LEXPAGE_STATE_DIR:-.}"
CURRENT_FILE="${STATE_DIR}/.current-image"   # contenu : <image> <commit> <version>
PREVIOUS_FILE="${STATE_DIR}/.previous-image"
PG_VOLUME="${LEXPAGE_PG_VOLUME:-lexpage_pgdata}"
export LEXPAGE_ENV_FILE="$ENV_FILE"
export LEXPAGE_PORT="${LEXPAGE_PORT:-8000}"
IMAGE=""

# Lecture des seules variables nécessaires au script (jamais affichées).
read_var() { sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1 | sed -e "s/^['\"]//" -e "s/['\"]$//"; }

compose() { LEXPAGE_IMAGE="$IMAGE" docker compose -f compose.prod.yaml "$@"; }

confirm() {
  [ "$YES" = 1 ] && return 0
  [ -t 0 ] || die "entrée non interactive : relancer avec --yes pour confirmer."
  local answer
  read -r -p "Continuer ? [o/N] " answer
  case "$answer" in o|O|oui|OUI|y|Y) ;; *) die "abandon, rien n'a été modifié." ;; esac
}

# ---------------------------------------------------------------------------------------------------
# Vérifications préalables
# ---------------------------------------------------------------------------------------------------
preflight() {
  command -v docker >/dev/null || die "docker est introuvable."
  docker compose version >/dev/null 2>&1 || die "le plugin « docker compose » est introuvable."
  docker info >/dev/null 2>&1 || die "le démon Docker est inaccessible (utilisateur absent du groupe docker ?)."
  command -v curl >/dev/null || die "curl est introuvable."

  [ -r "$ENV_FILE" ] || die "fichier d'environnement introuvable : $ENV_FILE (voir deploy/docs/DEPLOIEMENT.md)."
  local perms
  perms="$(stat -c '%a' "$ENV_FILE")"
  case "$perms" in
    600|400) ;;
    *) die "$ENV_FILE a les droits $perms : il contient des secrets, exécuter « chmod 600 $ENV_FILE »." ;;
  esac
  SITE_HOST="$(read_var DJANGO_ALLOWED_HOSTS | cut -d, -f1 | tr -d ' ')"
  [ -n "$SITE_HOST" ] || die "DJANGO_ALLOWED_HOSTS manque dans $ENV_FILE."
}

# Volume externe des données PostgreSQL (compose ne le crée ni ne le supprime) : créé au premier déploiement
# seulement. Absent alors qu'une version est déjà déployée, c'est une perte de données : on s'arrête sans rien créer.
ensure_pg_volume() {
  docker volume inspect "$PG_VOLUME" >/dev/null 2>&1 && return 0
  [ ! -f "$CURRENT_FILE" ] || die "le volume PostgreSQL ${PG_VOLUME} est introuvable alors qu'une version est déjà
déployée ($(cut -d' ' -f3 "$CURRENT_FILE")). Rien n'a été modifié. Restaurer une sauvegarde (deploy/docs/DEPLOIEMENT.md,
« Restaurer une sauvegarde ») ; pour repartir volontairement d'une base vide : docker volume create ${PG_VOLUME}."
  log "Premier déploiement : création du volume PostgreSQL ${PG_VOLUME}."
  docker volume create "$PG_VOLUME" >/dev/null || die "création du volume ${PG_VOLUME} impossible."
}

# PostgreSQL et Redis : démarrés (sans effet s'ils tournent déjà) et attendus jusqu'à leur healthcheck.
start_services() {
  ensure_pg_volume
  compose up -d --wait db redis \
    || die "PostgreSQL ou Redis ne démarre pas (« docker compose -f deploy/compose.prod.yaml logs db redis »)."
}

# Garde-fou : une base sans table django_migrations alors qu'une version est déjà déployée signale un volume
# perdu, ou une version majeure de PostgreSQL changée par LEXPAGE_PG_IMAGE (nouveau répertoire de données, vide).
check_not_empty() {
  [ -f "$CURRENT_FILE" ] || return 0
  local present
  present="$(compose exec -T db sh -c 'exec psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -XAt' \
    <<< "SELECT to_regclass('public.django_migrations') IS NOT NULL;")" || die "impossible d'interroger PostgreSQL."
  [ "$present" = "t" ] || die "la base est VIDE alors qu'une version est déjà déployée ($(cut -d' ' -f3 "$CURRENT_FILE")) :
volume ${PG_VOLUME} vide, ou version majeure de PostgreSQL changée (LEXPAGE_PG_IMAGE) ? Rien n'a été modifié. Voir
deploy/docs/DEPLOIEMENT.md (« Changer de version majeure de PostgreSQL ») ou restaurer une sauvegarde."
}

smoke_test() {
  local url="http://127.0.0.1:${LEXPAGE_PORT}"
  local code hashed static_dir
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
  hashed="$(compose exec -T web python -c \
    "import json; print(json.load(open('/app/app/static_pub/staticfiles.json'))['paths']['css/style.css'])")"
  static_dir="${LEXPAGE_STATIC_DIR:-./static_pub}"
  [ -s "${static_dir}/${hashed}" ] || { log "Statique haché absent : ${static_dir}/${hashed}"; return 1; }
  echo "Statique haché présent : ${hashed}"
}

save_state() {
  # $1 = image, $2 = commit, $3 = version. L'image courante devient « précédente » (sauf si inchangée).
  mkdir -p "$STATE_DIR"
  if [ -f "$CURRENT_FILE" ] && [ "$(cut -d' ' -f1 "$CURRENT_FILE")" != "$1" ]; then
    cp "$CURRENT_FILE" "$PREVIOUS_FILE"
  fi
  echo "$1 $2 $3" > "$CURRENT_FILE"
}

# Retour automatique après un échec de démarrage ou de smoke test.
auto_rollback() {
  log ""
  log "ÉCHEC du déploiement de ${IMAGE}."
  local previous=""
  [ -f "$CURRENT_FILE" ] && previous="$(cut -d' ' -f1 "$CURRENT_FILE")"
  if [ -n "$previous" ] && [ "$previous" != "$IMAGE" ] && docker image inspect "$previous" >/dev/null 2>&1; then
    log "Retour à ${previous} (sans reconstruction)."
    IMAGE="$previous"
    compose up -d --no-build --remove-orphans || true
    log "Attention : les migrations appliquées ne sont PAS annulées."
    log "Si l'ancienne version n'est pas compatible avec la base migrée, restaurer la sauvegarde : ${BACKUP_FILE:-aucune}."
  else
    log "Aucune image précédente à relancer (premier déploiement ?). Corriger la cause (journaux :"
    log "« docker compose -f deploy/compose.prod.yaml logs web »), puis relancer ce script,"
    log "ou restaurer la sauvegarde : ${BACKUP_FILE:-aucune}."
  fi
  exit 1
}

# ---------------------------------------------------------------------------------------------------
# --rollback : relance l'image précédente, sans reconstruction
# ---------------------------------------------------------------------------------------------------
if [ "$ROLLBACK" = 1 ]; then
  preflight
  [ -f "$PREVIOUS_FILE" ] || die "aucune image précédente enregistrée (${PREVIOUS_FILE}) : rien à relancer."
  read -r PREV_IMAGE PREV_COMMIT PREV_VERSION < "$PREVIOUS_FILE"
  docker image inspect "$PREV_IMAGE" >/dev/null 2>&1 \
    || die "l'image ${PREV_IMAGE} n'existe plus localement : « git checkout ${PREV_VERSION} » puis relancer sans --rollback."
  CUR_VERSION="inconnue"
  [ -f "$CURRENT_FILE" ] && CUR_VERSION="$(cut -d' ' -f3 "$CURRENT_FILE")"
  step "Retour arrière"
  echo "Version actuelle : ${CUR_VERSION}"
  echo "Version relancée : ${PREV_VERSION} (${PREV_COMMIT}), image ${PREV_IMAGE}"
  echo "Les migrations déjà appliquées ne sont PAS annulées. Si l'ancienne version est incompatible avec la"
  echo "base migrée, restaurer d'abord une sauvegarde de ${LEXPAGE_BACKUP_DIR:-./backups} (deploy/docs/DEPLOIEMENT.md, « Retour arrière »)."
  if [ "$DRY_RUN" = 1 ]; then echo "(--dry-run : rien n'est modifié)"; exit 0; fi
  confirm
  IMAGE="$PREV_IMAGE"
  compose up -d --no-build --remove-orphans || die "échec du démarrage de ${IMAGE}."
  step "Smoke test"
  smoke_test || die "le smoke test a échoué après le retour arrière."
  # Échange courante <-> précédente : on peut revenir en avant avec un nouveau --rollback.
  CURRENT_COPY="$(cat "$CURRENT_FILE" 2>/dev/null || true)"
  echo "${PREV_IMAGE} ${PREV_COMMIT} ${PREV_VERSION}" > "$CURRENT_FILE"
  if [ -n "$CURRENT_COPY" ]; then echo "$CURRENT_COPY" > "$PREVIOUS_FILE"; else rm -f "$PREVIOUS_FILE"; fi
  echo "Retour arrière réussi : ${PREV_VERSION}"
  exit 0
fi

# ---------------------------------------------------------------------------------------------------
# Mise à jour
# ---------------------------------------------------------------------------------------------------
preflight
command -v git >/dev/null || die "git est introuvable."
git -C "$ROOT" rev-parse --git-dir >/dev/null 2>&1 || die "$ROOT n'est pas un clone Git."
if [ "$ALLOW_DIRTY" != 1 ] && [ -n "$(git -C "$ROOT" status --porcelain)" ]; then
  git -C "$ROOT" status --short >&2
  die "l'arbre Git contient des modifications locales : les annuler (git stash / git checkout) avant de déployer."
fi

COMMIT="$(git -C "$ROOT" rev-parse --short=12 HEAD)"
VERSION="$(git -C "$ROOT" describe --tags --always --dirty 2>/dev/null || echo "$COMMIT")"
IMAGE="lexpage:${COMMIT}"

step "Version à déployer"
echo "Version : ${VERSION}"
echo "Commit  : $(git -C "$ROOT" log -1 --format='%H %s')"
echo "Image   : ${IMAGE}"
CUR_IMAGE=""
CUR_COMMIT=""
CUR_VERSION=""
if [ -f "$CURRENT_FILE" ]; then
  read -r CUR_IMAGE CUR_COMMIT CUR_VERSION < "$CURRENT_FILE"
  echo "Actuellement déployée : ${CUR_VERSION} (${CUR_COMMIT}), image ${CUR_IMAGE}"
  if git -C "$ROOT" cat-file -e "${CUR_COMMIT}^{commit}" 2>/dev/null && [ "$CUR_COMMIT" != "$COMMIT" ]; then
    echo "Commits à déployer (20 au plus) :"
    git -C "$ROOT" log --oneline "${CUR_COMMIT}..HEAD" | head -20 | sed 's/^/  /'
    changed="$(git -C "$ROOT" diff --name-only "${CUR_COMMIT}" HEAD -- 'app/*/migrations/*.py' | sed 's/^/  /')"
    if [ -n "$changed" ]; then echo "Migrations modifiées ou ajoutées :"; echo "$changed"; else echo "Aucune migration nouvelle."; fi
  fi
else
  echo "Aucune version enregistrée : premier déploiement (pas de retour automatique possible)."
fi
if [ "$SKIP_BACKUP" = 1 ]; then echo "ATTENTION : --skip-backup, la base ne sera PAS sauvegardée."; fi

if [ "$DRY_RUN" = 1 ]; then
  step "Plan (--dry-run : rien n'est modifié)"
  docker volume inspect "$PG_VOLUME" >/dev/null 2>&1 || echo "0. création du volume PostgreSQL ${PG_VOLUME} (absent)"
  echo "1. démarrage de PostgreSQL (service db) et de Redis, s'ils ne tournent pas"
  [ "$SKIP_BACKUP" = 1 ] || echo "2. sauvegarde pg_dump dans ${LEXPAGE_BACKUP_DIR:-./backups}"
  echo "3. construction de l'image ${IMAGE}"
  echo "4. migrate, puis copie des statiques et démarrage (docker compose up -d)"
  echo "5. smoke test HTTP sur http://127.0.0.1:${LEXPAGE_PORT} (Host: ${SITE_HOST})"
  exit 0
fi
confirm

step "PostgreSQL et Redis"
start_services
check_not_empty

BACKUP_FILE=""
if [ "$SKIP_BACKUP" = 1 ]; then
  step "Sauvegarde PostgreSQL : IGNORÉE (--skip-backup)"
else
  step "Sauvegarde PostgreSQL"
  BACKUP_FILE="$("$HERE/backup.sh")" || die "sauvegarde impossible : mise à jour annulée, rien n'a été modifié."
fi

step "Construction de l'image ${IMAGE}"
compose build web

# Versions correctives seulement : le tag de LEXPAGE_PG_IMAGE fixe la version majeure. Les conteneurs sont recréés
# sur les nouvelles images par le `up` du démarrage (les données restent dans le volume externe ${PG_VOLUME}).
step "Mise à jour des images PostgreSQL et Redis"
compose pull db redis || log "Avertissement : images non mises à jour (réseau ?), les images locales sont conservées."

step "Migrations"
if ! compose run --rm -T --no-deps web python manage.py migrate --noinput -v 2; then
  log ""
  log "ÉCHEC des migrations. Les conteneurs en cours n'ont pas été modifiés."
  log "Si la base est partiellement migrée, la restaurer depuis la sauvegarde : ${BACKUP_FILE:-aucune}"
  log "(deploy/docs/DEPLOIEMENT.md, « Retour arrière » : pg_restore --clean --if-exists dans le service db)."
  exit 1
fi

step "Démarrage"
compose up -d --no-build --remove-orphans || auto_rollback

step "Smoke test"
smoke_test || auto_rollback

save_state "$IMAGE" "$COMMIT" "$VERSION"

# Ne garde que l'image courante et la précédente (les autres images lexpage:* sont supprimées si inutilisées).
KEEP_PREVIOUS=""
[ -f "$PREVIOUS_FILE" ] && KEEP_PREVIOUS="$(cut -d' ' -f1 "$PREVIOUS_FILE")"
docker image ls lexpage --format '{{.Repository}}:{{.Tag}}' \
  | grep -v -x -e "$IMAGE" -e "${KEEP_PREVIOUS:-none}" \
  | xargs -r docker image rm >/dev/null 2>&1 || true

step "Terminé"
echo "Déploiement réussi : ${VERSION} (${IMAGE})"
[ -z "$BACKUP_FILE" ] || echo "Sauvegarde d'avant mise à jour : ${BACKUP_FILE}"
echo "Retour arrière rapide : deploy/update.sh --rollback"
