#!/usr/bin/env bash
# Répétition de la migration de données de Lexpage : ancien serveur (Python 3.6, Django 2.0, PostgreSQL 9.6)
# vers la pile cible (image Docker `prod`, PostgreSQL 19 et 17), avec le VRAI script deploy/update.sh.
#
# Deux étapes, exécutables séparément (la CI les sépare) :
#   old  Code de `master` dans python:3.6 + PostgreSQL 9.6 : migrate, loaddata devel, puis
#        `generate_fake_data` (données volumineuses créées SUR L'ANCIEN SCHÉMA, avant la migration, comme en
#        production), comptage des lignes et pg_dump -Fc avec le pg_dump 9.6. Produit old.dump et
#        old.counts.tsv dans le répertoire de travail.
#   new  Pour chaque version cible de PostgreSQL : pg_restore, comptages, puis deploy/update.sh (sauvegarde via
#        le service pgtools du compose, construction de l'image prod, migrate via host.docker.internal,
#        démarrage de gunicorn, smoke test), vérifications, smoke test HTTP complet et rapport Markdown.
#        PostgreSQL cible est configuré comme en production : il tourne sur le réseau de l'hôte (comme un PostgreSQL
#        installé sur l'hôte), écoute sur localhost et sur l'adresse du pont Docker, et son pg_hba.conf n'accepte les
#        connexions TCP du rôle applicatif QUE depuis LEXPAGE_DOCKER_SUBNET (sous-réseau fixe du compose) : une
#        connexion qui sortirait de ce sous-réseau (comme `docker run` sur le pont par défaut) y est refusée.
#
# Usage : scripts/rehearse_migration.sh [options]
#   --dump FICHIER     répéter sur un dump réel (pg_dump -Fc) : saute l'étape `old` (mode local, voir
#                      docs/MISE_EN_PRODUCTION.md). Ne jamais versionner ce fichier.
#   --stage old|new|all  étape à exécuter (défaut : all)
#   --targets "19 17"  versions de PostgreSQL cibles (défaut : "19 17")
#   --workdir DIR      répertoire de travail et des rapports (défaut : artifacts/rehearsal)
#   --old-dir DIR      code de `master` déjà extrait (défaut : git worktree de origin/master dans le workdir)
#   --scale N          multiplicateur de volume de generate_fake_data (défaut : 1 = environ 5 000 utilisateurs)
#   --login-user U --login-password P   compte de test pour le smoke test (défaut : fake_login, créé par
#                      generate_fake_data ; avec --dump, la connexion n'est testée que si ces options sont données)
#   --keep             ne supprime pas les conteneurs à la fin (débogage)
#
# Prérequis : docker (avec le plugin compose), curl, git, uv. Toutes les valeurs de ce script sont factices.
# Rapports : <workdir>/report-pg<version>.md (un par version cible), journaux dans <workdir>/logs/.
set -euo pipefail

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$SELF_DIR/.." && pwd)"

DUMP=""
STAGE="all"
TARGETS="19 17"
WORKDIR="$REPO/artifacts/rehearsal"
OLD_DIR=""
SCALE="1"
LOGIN_USER=""
LOGIN_PASSWORD=""
KEEP=0
while [ $# -gt 0 ]; do
  case "$1" in
    --dump) DUMP="${2:?--dump attend un fichier}"; shift ;;
    --stage) STAGE="${2:?}"; shift ;;
    --targets) TARGETS="${2:?}"; shift ;;
    --workdir) WORKDIR="${2:?}"; shift ;;
    --old-dir) OLD_DIR="${2:?}"; shift ;;
    --scale) SCALE="${2:?}"; shift ;;
    --login-user) LOGIN_USER="${2:?}"; shift ;;
    --login-password) LOGIN_PASSWORD="${2:?}"; shift ;;
    --keep) KEEP=1 ;;
    -h|--help) sed -n '2,/^set -euo/p' "${BASH_SOURCE[0]}" | sed -e '$d' -e 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Option inconnue : $1 (voir --help)" >&2; exit 2 ;;
  esac
  shift
done
case "$STAGE" in old|new|all) ;; *) echo "--stage attend old, new ou all" >&2; exit 2 ;; esac

mkdir -p "$WORKDIR/logs"
WORKDIR="$(cd "$WORKDIR" && pwd)"
LOGS="$WORKDIR/logs"
if [ -n "$DUMP" ]; then
  DUMP="$(cd "$(dirname "$DUMP")" && pwd)/$(basename "$DUMP")"
  [ -s "$DUMP" ] || { echo "Dump introuvable ou vide : $DUMP" >&2; exit 1; }
  STAGE="new"
  OLD_DUMP="$DUMP"
else
  OLD_DUMP="$WORKDIR/old.dump"
fi

# Valeurs factices : rien ici n'est un secret.
SUPERUSER_PW="rehearsal-superuser-pw"
APP_ROLE="lexpage"
APP_DB="lexpage"
APP_PW="rehearsal-app-pw"
NET="lexrehearsal-net"
PY_OLD_IMAGE="python:3.6-bullseye"
SITE_PORT="18000"
# Sous-réseau fixe du réseau compose : la SEULE source que pg_hba.conf accepte (comme en production).
DOCKER_SUBNET="${LEXPAGE_DOCKER_SUBNET:-172.30.249.0/24}"
export LEXPAGE_DOCKER_SUBNET="$DOCKER_SUBNET"

log() { printf '\n[%s] %s\n' "$(date -u +%H:%M:%S)" "$*"; }
die() { echo "ERREUR : $*" >&2; exit 1; }

cleanup() {
  status=$?
  if [ "$status" -ne 0 ]; then
    echo "::group::Conteneurs lexrehearsal-* au moment de l'échec" >&2
    docker ps -a --filter 'name=lexrehearsal' --format '{{.Names}} {{.Status}}' >&2 || true
    for c in $(docker ps -a --filter 'name=lexrehearsal' --format '{{.Names}}' 2>/dev/null); do
      echo "--- journaux de $c (60 dernières lignes)" >&2
      docker logs --tail 60 "$c" >&2 2>&1 || true
    done
    echo "::endgroup::" >&2
    [ -z "${REPORT:-}" ] || printf '\n## RÉSULTAT : ÉCHEC\n\nVoir les journaux dans le répertoire logs.\n' >> "$REPORT"
  fi
  if [ "$KEEP" != 1 ]; then
    for p in $TARGETS; do
      if [ -d "${WORKDIR}/pg${p}" ]; then
        (cd "$REPO/deploy" && LEXPAGE_IMAGE=lexpage:cleanup LEXPAGE_ENV_FILE="${WORKDIR}/pg${p}/lexpage.env" \
          COMPOSE_PROJECT_NAME="lexrehearsal${p}" docker compose -f compose.prod.yaml down -v --remove-orphans >/dev/null 2>&1) || true
      fi
    done
    # shellcheck disable=SC2046
    docker rm -f $(docker ps -aq --filter 'name=lexrehearsal' 2>/dev/null) >/dev/null 2>&1 || true
    docker network rm "$NET" >/dev/null 2>&1 || true
    # shellcheck disable=SC2046
    docker network rm $(docker network ls -q --filter 'name=lexrehearsal' 2>/dev/null) >/dev/null 2>&1 || true
  fi
  exit "$status"
}
trap cleanup EXIT

# --- Outils --------------------------------------------------------------------------------------------------

wait_pg() { # conteneur
  for _ in $(seq 1 90); do
    # Pendant l'initialisation, l'image n'écoute que sur le socket : le test TCP attend le vrai serveur.
    if docker exec "$1" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  die "PostgreSQL ($1) ne démarre pas."
}

table_counts() { # conteneur base fichier-de-sortie
  docker exec -i "$1" psql -U postgres -d "$2" -X -At -F $'\t' > "$3" <<'SQL'
SELECT format('SELECT %L, count(*) FROM %I.%I', tablename, schemaname, tablename) FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename \gexec
SQL
}

sql() { # conteneur base requête...  (sortie brute, sans en-têtes)
  local c="$1" db="$2"
  shift 2
  docker exec -i "$c" psql -U postgres -d "$db" -X -At -v ON_ERROR_STOP=1 "$@"
}

checks() { uv run --no-project --with requests python -I "$SELF_DIR/rehearse_checks.py" "$@"; }

now() { date +%s; }

# --- Étape « old » : ancien schéma, données volumineuses, pg_dump 9.6 -------------------------------------------

stage_old() {
  log "ÉTAPE OLD : code de master (Python 3.6, Django 2.0) sur PostgreSQL 9.6"
  local out="$WORKDIR/old-out"
  mkdir -p "$out"
  if [ -z "$OLD_DIR" ]; then
    OLD_DIR="$WORKDIR/old-master"
    rm -rf "$OLD_DIR"
    git -C "$REPO" worktree prune
    git -C "$REPO" worktree add --detach "$OLD_DIR" origin/master
  fi
  OLD_DIR="$(cd "$OLD_DIR" && pwd)"
  [ -f "$OLD_DIR/requirements_prod.txt" ] || die "$OLD_DIR ne contient pas le code de master (requirements_prod.txt)."
  # La commande vit sur update/modernisation : on la copie telle quelle dans l'arbre de master.
  mkdir -p "$OLD_DIR/app/commons/management/commands"
  cp "$REPO/app/commons/management/__init__.py" "$OLD_DIR/app/commons/management/"
  cp "$REPO/app/commons/management/commands/__init__.py" "$REPO/app/commons/management/commands/generate_fake_data.py" \
    "$OLD_DIR/app/commons/management/commands/"

  docker network create "$NET" >/dev/null 2>&1 || true
  docker rm -f lexrehearsal-pg96 lexrehearsal-redis6 >/dev/null 2>&1 || true
  docker run -d --name lexrehearsal-pg96 --network "$NET" -e POSTGRES_DB=appdb -e POSTGRES_PASSWORD=old-rehearsal-pw postgres:9.6 >/dev/null
  docker run -d --name lexrehearsal-redis6 --network "$NET" redis:6 >/dev/null
  wait_pg lexrehearsal-pg96

  # Recette de master (tests.yml) : pip install -r requirements_*.txt dans python:3.6-bullseye (image complète,
  # qui contient gcc et libpq-dev : setup-bullseye-apt.sh n'est pas nécessaire sans installation apt).
  log "Installation de l'ancienne pile, migrate, loaddata devel et generate_fake_data (échelle ${SCALE})"
  docker run --rm --network "$NET" -v "$OLD_DIR:/old" -v "$out:/out" -w /old \
    -e DJANGO_SETTINGS_MODULE=settings_ci -e POSTGRES_HOST=lexrehearsal-pg96 -e POSTGRES_PASSWORD=old-rehearsal-pw \
    -e REDIS_LOCATION=lexrehearsal-redis6:6379 -e PYTHONDONTWRITEBYTECODE=1 -e PIP_DISABLE_PIP_VERSION_CHECK=1 \
    -e SCALE="$SCALE" "$PY_OLD_IMAGE" bash -euc '
      now() { date +%s; }
      t=$(now); pip install --no-cache-dir --quiet -r requirements_prod.txt; echo "TIMING pip $(( $(now) - t ))"
      { python --version; pip freeze | grep -i -E "^(django|psycopg2|django-redis-cache|redis|gunicorn|markdown)=="; } > /out/old-python.txt
      cd app
      t=$(now); python manage.py migrate --noinput; echo "TIMING migrate-old $(( $(now) - t ))"
      t=$(now); python manage.py loaddata devel; echo "TIMING loaddata $(( $(now) - t ))"
      t=$(now); python manage.py generate_fake_data --force --scale "$SCALE"; echo "TIMING generate $(( $(now) - t ))"
    ' 2>&1 | tee "$LOGS/old-stage.log"

  table_counts lexrehearsal-pg96 appdb "$WORKDIR/old.counts.tsv"
  log "pg_dump -Fc avec le pg_dump 9.6 (simule la sauvegarde faite sur l'ancien serveur)"
  local t0
  t0="$(now)"
  docker exec lexrehearsal-pg96 pg_dump -U postgres -Fc appdb > "$WORKDIR/old.dump"
  {
    echo "dump_seconds=$(( $(now) - t0 ))"
    echo "dump_bytes=$(stat -c %s "$WORKDIR/old.dump")"
    echo "pg_dump=$(docker exec lexrehearsal-pg96 pg_dump --version)"
    echo "server=$(sql lexrehearsal-pg96 appdb -c 'SELECT version()')"
    echo "encoding=$(sql lexrehearsal-pg96 appdb -c 'SHOW server_encoding')"
    echo "db_size=$(sql lexrehearsal-pg96 appdb -c "SELECT pg_size_pretty(pg_database_size('appdb'))")"
    echo "hash=$(sql lexrehearsal-pg96 appdb -c "SELECT split_part(password, '\$', 1) || '\$' || split_part(password, '\$', 2) FROM auth_user WHERE username = 'fake_login'")"
    grep '^TIMING' "$LOGS/old-stage.log" | sed 's/^TIMING /timing_/; s/ /=/'
  } > "$out/old-info.txt"
  cat "$out/old-info.txt"
  cp "$out/old-info.txt" "$WORKDIR/old-info.txt"
  cp "$out/old-python.txt" "$WORKDIR/old-python.txt"
  if [ "$KEEP" != 1 ]; then
    docker rm -f lexrehearsal-pg96 lexrehearsal-redis6 >/dev/null 2>&1 || true
  fi
  git -C "$REPO" worktree remove --force "$WORKDIR/old-master" >/dev/null 2>&1 || true
}

# --- Étape « new » : une version cible de PostgreSQL --------------------------------------------------------------

info() { sed -n "s/^$1=//p" "$WORKDIR/old-info.txt" 2>/dev/null | head -n 1; }

stage_new_target() { # version
  local v="$1"
  local port=$((54000 + v)) name="lexrehearsal-pg$v"
  local dir="$WORKDIR/pg$v"
  REPORT="$WORKDIR/report-pg$v.md"
  rm -rf "$dir"
  mkdir -p "$dir/static_pub/images/avatars" "$dir/media_pub" "$dir/backups" "$dir/state"
  # Les répertoires sont écrits par l'UID 10001 des conteneurs : on les ouvre (répétition jetable).
  chmod 777 "$dir/static_pub" "$dir/static_pub/images" "$dir/static_pub/images/avatars" "$dir/media_pub" "$dir/backups" "$dir/state"
  : > "$REPORT"
  r() { printf '%s\n' "$*" >> "$REPORT"; }

  log "ÉTAPE NEW : restauration dans PostgreSQL $v puis deploy/update.sh"
  docker rm -f "$name" >/dev/null 2>&1 || true
  # PostgreSQL dans le réseau de l'hôte (--network host), comme un PostgreSQL installé sur l'hôte en production :
  # les conteneurs le joignent via host.docker.internal (passerelle du pont Docker) en conservant leur adresse source,
  # que pg_hba.conf peut donc filtrer (un port publié passerait par un NAT et masquerait la source). Il écoute sur
  # localhost et sur l'adresse du pont, comme dans docs/DEPLOIEMENT.md. PGPORT : port propre à cette cible, pris en
  # compte aussi par les `docker exec` (psql, pg_restore, pg_isready).
  local bridge_gw
  bridge_gw="$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}')"
  [ -n "$bridge_gw" ] || die "adresse du pont Docker introuvable."
  docker run -d --name "$name" --network host -e PGPORT="$port" -e POSTGRES_PASSWORD="$SUPERUSER_PW" "postgres:$v" \
    -c "port=$port" -c "listen_addresses=localhost,$bridge_gw" >/dev/null
  wait_pg "$name"
  # pg_hba.conf de production (docs/DEPLOIEMENT.md) : le socket local (docker exec, restauration) puis UNE règle TCP,
  # limitée au rôle applicatif, à sa base et au sous-réseau fixe du compose. Plus de « host all all all » de l'image.
  docker exec -i "$name" sh -c 'cat > "$PGDATA/pg_hba.conf"' <<HBA
local   all        all                                trust
host    $APP_DB    $APP_ROLE    $DOCKER_SUBNET    scram-sha-256
HBA
  sql "$name" postgres -c 'SELECT pg_reload_conf()' >/dev/null

  sql "$name" postgres <<SQL
SET password_encryption = 'scram-sha-256';
CREATE ROLE $APP_ROLE LOGIN PASSWORD '$APP_PW';
CREATE DATABASE $APP_DB OWNER $APP_ROLE ENCODING 'UTF8' TEMPLATE template0;
SQL

  # Restauration. Le schéma public et le plpgsql du dump existent déjà dans la base cible (un dump de 9.6 contient
  # CREATE SCHEMA public) et le COMMENT sur plpgsql échouerait sous --role : on les retire de la liste.
  docker cp "$OLD_DUMP" "$name:/tmp/old.dump"
  docker exec "$name" pg_restore --list /tmp/old.dump > "$dir/restore.list.full"
  grep -v -E ' SCHEMA - public |EXTENSION - plpgsql|COMMENT - EXTENSION plpgsql' "$dir/restore.list.full" > "$dir/restore.list"
  docker cp "$dir/restore.list" "$name:/tmp/restore.list"
  local t0
  t0="$(now)"
  docker exec "$name" pg_restore -U postgres -d "$APP_DB" --no-owner --no-acl --role="$APP_ROLE" \
    --exit-on-error -L /tmp/restore.list /tmp/old.dump 2>&1 | tee "$LOGS/restore-pg$v.log"
  local restore_seconds=$(( $(now) - t0 ))
  local foreign_owner
  foreign_owner="$(sql "$name" "$APP_DB" -c "SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tableowner <> '$APP_ROLE'")"
  [ "$foreign_owner" = "0" ] || die "des tables n'appartiennent pas à $APP_ROLE après la restauration."

  table_counts "$name" "$APP_DB" "$dir/restored.counts.tsv"
  local smoke_user="$LOGIN_USER" smoke_password="$LOGIN_PASSWORD"
  if [ -z "$DUMP" ] && [ -z "$smoke_user" ]; then smoke_user="fake_login"; smoke_password="rehearsal-password"; fi
  local hash_before=""
  if [ -n "$smoke_user" ]; then
    hash_before="$(sql "$name" "$APP_DB" -c "SELECT split_part(password, '\$', 1) || '\$' || split_part(password, '\$', 2) FROM auth_user WHERE username = '$smoke_user'")"
  fi

  # --- Rapport : en-tête, versions
  r "# Répétition de migration : PostgreSQL 9.6 vers PostgreSQL $v"
  r ""
  r "- Date (UTC) : $(date -u '+%Y-%m-%d %H:%M')"
  r "- Commit répété : \`$(git -C "$REPO" rev-parse --short=12 HEAD)\` ($(git -C "$REPO" describe --tags --always 2>/dev/null || true))"
  if [ -n "$DUMP" ]; then r "- Source : dump fourni (\`--dump\`), étape d'ancien schéma sautée"; else r "- Source : ancien schéma de \`master\` + \`generate_fake_data --scale $SCALE\`"; fi
  r ""
  r "## Versions"
  r ""
  r "| Élément | Version |"
  r "| --- | --- |"
  if [ -z "$DUMP" ]; then
    r "| Ancien serveur de base | $(info server) |"
    r "| pg_dump de l'ancien serveur | $(info pg_dump) |"
    r "| Ancienne pile Python | $(sed -n 1p "$WORKDIR/old-python.txt") ; $(sed -n '2,$p' "$WORKDIR/old-python.txt" | tr '\n' ' ') |"
  fi
  r "| Serveur cible | $(sql "$name" "$APP_DB" -c 'SELECT version()') |"
  r "| pg_restore de la cible | $(docker exec "$name" pg_restore --version) |"
  r "| Archive restaurée | $(grep -E 'Dumped (from|by)' "$dir/restore.list.full" | sed 's/^; //' | tr '\n' ';') |"
  r "| Docker | $(docker version --format '{{.Server.Version}}') ; $(docker compose version --short) |"

  # --- Configuration de l'application (fichier d'environnement comme sur le serveur)
  cat > "$dir/lexpage.env" <<ENV
DJANGO_SECRET_KEY=rehearsal-only-secret-key-0123456789-abcdefghijklmnopqrstuvwxyz
DJANGO_ALLOWED_HOSTS=localhost
DJANGO_CSRF_TRUSTED_ORIGINS=https://localhost
DJANGO_SECURE_PROXY_SSL_HEADER=true
POSTGRES_DB=$APP_DB
POSTGRES_USER=$APP_ROLE
POSTGRES_PASSWORD=$APP_PW
POSTGRES_HOST=host.docker.internal
POSTGRES_PORT=$port
REDIS_LOCATION=redis:6379
RECAPTCHA_PUBLIC_KEY=rehearsal-public
RECAPTCHA_PRIVATE_KEY=rehearsal-private
GUNICORN_WORKERS=2
ENV
  chmod 600 "$dir/lexpage.env"
  [ ! -f "$REPO/deploy/.env" ] || die "deploy/.env existe : le déplacer, il fausserait la répétition."

  export LEXPAGE_ENV_FILE="$dir/lexpage.env" LEXPAGE_STATIC_DIR="$dir/static_pub" LEXPAGE_MEDIA_DIR="$dir/media_pub"
  export LEXPAGE_BACKUP_DIR="$dir/backups" LEXPAGE_STATE_DIR="$dir/state" LEXPAGE_PORT="$SITE_PORT"
  export LEXPAGE_PG_IMAGE="postgres:$v" COMPOSE_PROJECT_NAME="lexrehearsal$v"

  # --- Vérifications du serveur cible : encodage, SCRAM, pg_hba
  local encoding scram hba_md5 password_encryption
  encoding="$(sql "$name" postgres -c "SELECT pg_encoding_to_char(encoding) FROM pg_database WHERE datname = '$APP_DB'")"
  scram="$(sql "$name" postgres -c "SELECT left(rolpassword, 14) FROM pg_authid WHERE rolname = '$APP_ROLE'")"
  password_encryption="$(sql "$name" postgres -c 'SHOW password_encryption')"
  hba_md5="$(sql "$name" postgres -c "SELECT count(*) FROM pg_hba_file_rules WHERE auth_method = 'md5'")"
  [ "$encoding" = "UTF8" ] || die "encodage de la base : $encoding (UTF8 attendu)."
  [ "$scram" = 'SCRAM-SHA-256$' ] || die "le mot de passe du rôle n'est pas stocké en SCRAM ($scram)."
  [ "$hba_md5" = "0" ] || die "pg_hba.conf contient $hba_md5 règle(s) md5."
  local hba
  hba="$(sql "$name" postgres -c "SELECT format('%s %s %s %s %s', type, database, user_name, coalesce(address, '-'), auth_method) FROM pg_hba_file_rules ORDER BY line_number" | sed 's/^/    /')"
  r ""
  r "## Serveur cible (PostgreSQL $v)"
  r ""
  r "- Encodage de la base \`$APP_DB\` : **$encoding** ; \`password_encryption\` : **$password_encryption**"
  r "- Mot de passe du rôle \`$APP_ROLE\` : vérifié **SCRAM-SHA-256** (préfixe \`$scram\`) ; règles \`md5\` dans pg_hba : **$hba_md5**"
  r "- PostgreSQL dans le réseau de l'hôte, \`listen_addresses = localhost,$bridge_gw\` (adresse du pont Docker) ; connexions TCP du rôle accessibles **uniquement** depuis le sous-réseau fixe du compose (\`$DOCKER_SUBNET\`), comme en production"
  r "- Règles pg_hba appliquées (aucune règle \`host all all all\`) :"
  r ""
  r '```'
  r "$hba"
  r '```'

  # --- Volumes et restauration
  r ""
  r "## Volumes et restauration"
  r ""
  r "| Élément | Valeur |"
  r "| --- | --- |"
  if [ -z "$DUMP" ]; then
    r "| Durée de la génération des données (ancien schéma) | $(info timing_generate) s |"
    r "| Taille de la base 9.6 | $(info db_size) |"
    r "| Durée du pg_dump -Fc 9.6 | $(info dump_seconds) s |"
  fi
  r "| Taille du dump | $(du -h "$OLD_DUMP" | cut -f1) |"
  r "| Durée du pg_restore dans PostgreSQL $v | ${restore_seconds} s |"
  r "| Taille de la base après restauration | $(sql "$name" "$APP_DB" -c "SELECT pg_size_pretty(pg_database_size('$APP_DB'))") |"

  if [ -z "$DUMP" ]; then
    r ""
    r "### Comptage des lignes : ancien serveur 9.6 vers PostgreSQL $v restauré (avant migration)"
    r ""
    checks compare-counts "$WORKDIR/old.counts.tsv" "$dir/restored.counts.tsv" --before-label "9.6" --after-label "$v restauré" > "$dir/compare-restore.md" \
      || { cat "$dir/compare-restore.md" >> "$REPORT"; die "la restauration a perdu ou modifié des lignes."; }
    cat "$dir/compare-restore.md" >> "$REPORT"
  fi

  # --- Déploiement avec le vrai script : sauvegarde, build, migrate, démarrage, smoke test
  log "deploy/update.sh --yes (sauvegarde, build de l'image prod, migrate, démarrage, smoke test)"
  local update_args=(--yes)
  [ -z "$(git -C "$REPO" status --porcelain)" ] || update_args+=(--allow-dirty)
  "$REPO/deploy/update.sh" --dry-run "${update_args[@]}" > "$LOGS/update-dryrun-pg$v.log" 2>&1 || { cat "$LOGS/update-dryrun-pg$v.log"; die "update.sh --dry-run a échoué."; }
  t0="$(now)"
  "$REPO/deploy/update.sh" "${update_args[@]}" 2>&1 | tee "$LOGS/update-pg$v.log"
  local update_seconds=$(( $(now) - t0 ))
  local image
  image="$(cut -d' ' -f1 "$dir/state/.current-image")"
  compose_run() { (cd "$REPO/deploy" && LEXPAGE_IMAGE="$image" docker compose -f compose.prod.yaml run --rm -T --no-deps web "$@"); }

  local backup
  backup="$(find "$dir/backups" -name 'lexpage-*.dump' | head -n 1)"
  [ -s "$backup" ] || die "update.sh n'a produit aucune sauvegarde."
  docker exec -i "$name" pg_restore --list < "$backup" > "$dir/backup.list"

  r ""
  r "## Déploiement par \`deploy/update.sh\` (image \`prod\`, migrate via \`host.docker.internal\`)"
  r ""
  r "- Durée totale de \`update.sh\` (sauvegarde, build Docker sans cache local, migrate, démarrage, smoke test) : **${update_seconds} s**"
  r "- Sauvegarde \`pg_dump\` faite par update.sh via le service \`pgtools\` du compose (image \`postgres:$v\`, réseau du compose : seul sous-réseau accepté par pg_hba) : $(du -h "$backup" | cut -f1), $(wc -l < "$dir/backup.list") entrées lisibles par \`pg_restore --list\`"
  r "- Versions de l'image prod : $(compose_run python -c 'import sys, django, psycopg, gunicorn; print("Python", sys.version.split()[0], "; Django", django.get_version(), "; psycopg", psycopg.__version__, "; gunicorn", gunicorn.__version__)')"
  # Sous-réseau FIXE du réseau compose (pour pg_hba.conf et le pare-feu) : il doit être celui demandé.
  local want_subnet="${LEXPAGE_DOCKER_SUBNET:-172.30.249.0/24}" got_subnet
  got_subnet="$(docker network inspect "${COMPOSE_PROJECT_NAME}_default" --format '{{(index .IPAM.Config 0).Subnet}}')"
  [ "$got_subnet" = "$want_subnet" ] || die "sous-réseau du réseau compose : $got_subnet au lieu de $want_subnet."
  r "- Réseau compose \`${COMPOSE_PROJECT_NAME}_default\` : sous-réseau fixe **$got_subnet** (celui à autoriser dans \`pg_hba.conf\`) ; volumes de l'hôte montés avec \`:z\` (sans effet hors SELinux)"

  # Politique réseau de production, vérifiée dans les deux sens (le réseau compose existe maintenant) :
  # le pont par défaut est refusé (c'est ce que ferait un `docker run` de sauvegarde mal conçu), le réseau compose accepté.
  local net_compose="${COMPOSE_PROJECT_NAME}_default" bridge_refused wrong_password_refused
  if docker run --rm --add-host host.docker.internal:host-gateway -e PGPASSWORD="$APP_PW" "postgres:$v" \
      psql -h host.docker.internal -p "$port" -U "$APP_ROLE" -d "$APP_DB" -Atc 'SELECT 1' > "$LOGS/hba-bridge-pg$v.log" 2>&1; then
    die "connexion depuis le pont Docker par défaut (hors du sous-réseau $DOCKER_SUBNET) acceptée : pg_hba.conf n'est pas restrictif."
  fi
  bridge_refused="$(grep -o 'no pg_hba.conf entry[^"]*"[^"]*"' "$LOGS/hba-bridge-pg$v.log" | head -n 1)"
  [ -n "$bridge_refused" ] || die "le refus depuis le pont par défaut n'a pas la forme attendue : $(cat "$LOGS/hba-bridge-pg$v.log")"
  docker run --rm --network "$net_compose" --add-host host.docker.internal:host-gateway -e PGPASSWORD="$APP_PW" "postgres:$v" \
    psql -h host.docker.internal -p "$port" -U "$APP_ROLE" -d "$APP_DB" -Atc 'SELECT 1' > "$LOGS/hba-compose-pg$v.log" 2>&1 \
    || { cat "$LOGS/hba-compose-pg$v.log"; die "connexion depuis le réseau compose refusée."; }
  if docker run --rm --network "$net_compose" --add-host host.docker.internal:host-gateway -e PGPASSWORD=wrong-password "postgres:$v" \
      psql -h host.docker.internal -p "$port" -U "$APP_ROLE" -d "$APP_DB" -Atc 'SELECT 1' > "$LOGS/auth-negative-pg$v.log" 2>&1; then
    die "connexion avec un mauvais mot de passe acceptée !"
  fi
  wrong_password_refused="$(grep -o 'password authentication failed[^"]*' "$LOGS/auth-negative-pg$v.log" | head -n 1)"
  [ -n "$wrong_password_refused" ] || die "le refus d'un mauvais mot de passe n'a pas la forme attendue : $(cat "$LOGS/auth-negative-pg$v.log")"
  r "- Connexion à PostgreSQL via \`host.docker.internal\` : depuis le réseau compose avec le bon mot de passe **acceptée** ; depuis le pont Docker par défaut (hors sous-réseau autorisé) **refusée** (\`$bridge_refused\`) ; depuis le réseau compose avec un mauvais mot de passe **refusée** (\`$wrong_password_refused\`)"

  # Diagnostic réseau (deploy/check.sh) : connexion de la sauvegarde et de l'application, sous-réseau, listen_addresses.
  "$REPO/deploy/check.sh" > "$LOGS/check-pg$v.log" 2>&1 || { cat "$LOGS/check-pg$v.log"; die "deploy/check.sh a signalé un échec."; }
  grep -q "listen_addresses = localhost,$bridge_gw" "$LOGS/check-pg$v.log" || { cat "$LOGS/check-pg$v.log"; die "deploy/check.sh : listen_addresses inattendu."; }
  r "- \`deploy/check.sh\` (connexion de la sauvegarde par pgtools, sous-réseau du compose, \`listen_addresses\`, connexion de l'application) : aucun échec"
  r ""
  r "### Durée de chaque migration appliquée"
  r ""
  checks migration-times "$LOGS/update-pg$v.log" | tee "$dir/migration-times.md" >> "$REPORT"

  # --- Vérifications Django
  log "Vérifications Django avec l'image prod"
  compose_run python manage.py migrate --check > "$LOGS/migrate-check-pg$v.log" 2>&1 || { cat "$LOGS/migrate-check-pg$v.log"; die "migrate --check : des migrations restent à appliquer."; }
  # Avec les réglages de développement/build (SITE_SCHEME=http), le code ne doit avoir aucune migration manquante
  # (comme le job lint de ci.yml). Sans base de données : settings_build utilise SQLite en mémoire.
  compose_run python manage.py makemigrations --check --dry-run --skip-checks --settings=settings_build > "$LOGS/makemigrations-check-pg$v.log" 2>&1 \
    || { cat "$LOGS/makemigrations-check-pg$v.log"; die "makemigrations --check : le code a des migrations manquantes."; }
  # Avec settings_production (SITE_SCHEME=https), il ne doit pas non plus y avoir de différence : le champ
  # Profile.avatar est statique (la règle https seulement est dans le formulaire, pas dans le modèle).
  compose_run python manage.py makemigrations --check --dry-run > "$LOGS/makemigrations-check-prod-pg$v.log" 2>&1 \
    || { cat "$LOGS/makemigrations-check-prod-pg$v.log"; die "makemigrations --check (settings_production) : le code a des migrations manquantes."; }
  compose_run python manage.py check --deploy --fail-level ERROR > "$LOGS/check-deploy-pg$v.log" 2>&1 || { cat "$LOGS/check-deploy-pg$v.log"; die "check --deploy : erreur."; }
  compose_run python manage.py migrate --noinput > "$LOGS/migrate-again-pg$v.log" 2>&1 || die "second migrate en échec."
  grep -q 'No migrations to apply' "$LOGS/migrate-again-pg$v.log" || { cat "$LOGS/migrate-again-pg$v.log"; die "le second migrate n'est pas sans effet."; }
  r ""
  r "### Vérifications Django"
  r ""
  r "| Commande | Résultat |"
  r "| --- | --- |"
  r "| \`migrate --check\` | OK |"
  r "| \`makemigrations --check --dry-run\` (réglages de build) | OK |"
  r "| \`makemigrations --check --dry-run\` (settings_production) | OK |"
  r "| \`check --deploy --fail-level ERROR\` | OK ($(sed -n 's/.*identified \([0-9]*\) issue.*/\1/p' "$LOGS/check-deploy-pg$v.log" | head -n 1 | grep . || echo 0) avertissement(s), HSTS et redirection SSL étant laissés au reverse proxy) |"
  r "| second \`migrate\` | « No migrations to apply » (idempotent) |"

  table_counts "$name" "$APP_DB" "$dir/after.counts.tsv"
  r ""
  r "### Comptage des lignes : avant migration (restauré) vers après migration"
  r ""
  r "\`django_migrations\` augmente (migrations de Django appliquées) ; \`auth_permission\` et \`django_content_type\` sont régénérés par Django (permissions « view », types de contenu)."
  r ""
  checks compare-counts "$dir/restored.counts.tsv" "$dir/after.counts.tsv" --allow-growth django_migrations --allow-change auth_permission django_content_type \
    --before-label "avant migrate" --after-label "après migrate" > "$dir/compare-migrate.md" \
    || { cat "$dir/compare-migrate.md" >> "$REPORT"; die "la migration a perdu ou modifié des lignes."; }
  cat "$dir/compare-migrate.md" >> "$REPORT"

  # --- Smoke test HTTP complet sur gunicorn (conteneur web de compose)
  log "Smoke test HTTP sur gunicorn"
  local message_id post_id profile_user
  message_id="$(sql "$name" "$APP_DB" -c 'SELECT min(id) FROM board_message')"
  post_id="$(sql "$name" "$APP_DB" -c 'SELECT min(id) FROM blog_blogpost WHERE status = 4')"
  profile_user="$(sql "$name" "$APP_DB" -c 'SELECT username FROM auth_user WHERE is_active ORDER BY id LIMIT 1')"
  r ""
  r "## Smoke test HTTP (gunicorn de l'image prod, \`requests\`, jeton CSRF)"
  r ""
  checks smoke --base-url "http://127.0.0.1:$SITE_PORT" --host localhost --username "$smoke_user" --password "$smoke_password" \
    --static-dir "$dir/static_pub" --message-id "$message_id" --post-id "$post_id" --profile-user "$profile_user" \
    > "$dir/smoke.md" || { cat "$dir/smoke.md" >> "$REPORT"; cat "$dir/smoke.md"; die "smoke test HTTP en échec."; }
  cat "$dir/smoke.md" >> "$REPORT"

  if [ -n "$smoke_user" ]; then
    local hash_after
    hash_after="$(sql "$name" "$APP_DB" -c "SELECT split_part(password, '\$', 1) || '\$' || split_part(password, '\$', 2) FROM auth_user WHERE username = '$smoke_user'")"
    r ""
    r "- Hachage du mot de passe de \`$smoke_user\` : \`$hash_before\` avant la connexion, \`$hash_after\` après (mise à jour automatique)"
    [ "$hash_before" != "$hash_after" ] || die "le hachage du mot de passe n'a pas été mis à jour à la connexion ($hash_after)."
  fi

  # --- Avatars enregistrés en http:// avant le passage à HTTPS : commande https_avatars (runbook, section 4)
  log "https_avatars : réécriture des avatars http:// du site"
  sql "$name" "$APP_DB" -c "UPDATE profile_profile SET avatar = 'http://localhost/static/images/avatars/rehearsal-' || id || '.upload' WHERE id IN (SELECT id FROM profile_profile ORDER BY id LIMIT 3); UPDATE profile_profile SET avatar = 'http://avatars.invalid/rehearsal.png' WHERE id = (SELECT id FROM profile_profile ORDER BY id OFFSET 3 LIMIT 1)" > /dev/null
  local http_before
  http_before="$(sql "$name" "$APP_DB" -c "SELECT count(*) FROM profile_profile WHERE avatar LIKE 'http://localhost/%'")"
  [ "$http_before" = "3" ] || die "préparation des avatars http:// : $http_before au lieu de 3."
  compose_run python manage.py https_avatars --dry-run > "$LOGS/https-avatars-dry-pg$v.log" 2>&1 || { cat "$LOGS/https-avatars-dry-pg$v.log"; die "https_avatars --dry-run a échoué."; }
  grep -q '^3 avatar(s) en http:// à réécrire' "$LOGS/https-avatars-dry-pg$v.log" || { cat "$LOGS/https-avatars-dry-pg$v.log"; die "https_avatars --dry-run : décompte inattendu."; }
  [ "$(sql "$name" "$APP_DB" -c "SELECT count(*) FROM profile_profile WHERE avatar LIKE 'http://localhost/%'")" = "3" ] || die "https_avatars --dry-run a modifié des avatars."
  compose_run python manage.py https_avatars > "$LOGS/https-avatars-pg$v.log" 2>&1 || { cat "$LOGS/https-avatars-pg$v.log"; die "https_avatars a échoué."; }
  [ "$(sql "$name" "$APP_DB" -c "SELECT count(*) FROM profile_profile WHERE avatar LIKE 'http://localhost/%'")" = "0" ] || die "https_avatars : des avatars du site restent en http://."
  [ "$(sql "$name" "$APP_DB" -c "SELECT count(*) FROM profile_profile WHERE avatar LIKE 'https://localhost/static/images/avatars/rehearsal-%'")" = "3" ] || die "https_avatars : les 3 avatars n'ont pas été réécrits en https://."
  [ "$(sql "$name" "$APP_DB" -c "SELECT count(*) FROM profile_profile WHERE avatar = 'http://avatars.invalid/rehearsal.png'")" = "1" ] || die "https_avatars a modifié un avatar externe."
  compose_run python manage.py https_avatars > "$LOGS/https-avatars-again-pg$v.log" 2>&1 || die "second https_avatars en échec."
  grep -q '^0 avatar(s) en http:// réécrits' "$LOGS/https-avatars-again-pg$v.log" || { cat "$LOGS/https-avatars-again-pg$v.log"; die "https_avatars n'est pas idempotent."; }
  r ""
  r "- \`manage.py https_avatars\` : 3 avatars \`http://localhost/...\` générés avant l'exécution, \`--dry-run\` sans effet, puis réécrits en \`https://\` ; l'avatar externe \`http://avatars.invalid/...\` n'est pas modifié ; seconde exécution : 0 avatar (idempotent)"

  # --- prune-static.sh : fichiers hachés obsolètes supprimés, avatars jamais touchés
  log "prune-static.sh : nettoyage des statiques hachés obsolètes"
  local stale="css/rehearsal-stale.0123456789ab.css" avatar_lookalike="images/avatars/rehearsal-keep.0123456789ab.png"
  docker run --rm -v "$dir/static_pub:/static:z" "$image" touch "/static/$stale" "/static/$avatar_lookalike"
  [ -e "$dir/static_pub/$stale" ] || die "préparation de prune-static : fichier obsolète absent."
  "$REPO/deploy/prune-static.sh" --dry-run > "$LOGS/prune-static-dry-pg$v.log" 2>&1 || { cat "$LOGS/prune-static-dry-pg$v.log"; die "prune-static.sh --dry-run a échoué."; }
  grep -q "$stale" "$LOGS/prune-static-dry-pg$v.log" || { cat "$LOGS/prune-static-dry-pg$v.log"; die "prune-static.sh --dry-run ne signale pas le fichier obsolète."; }
  [ -e "$dir/static_pub/$stale" ] || die "prune-static.sh --dry-run a supprimé un fichier."
  "$REPO/deploy/prune-static.sh" --yes > "$LOGS/prune-static-pg$v.log" 2>&1 || { cat "$LOGS/prune-static-pg$v.log"; die "prune-static.sh a échoué."; }
  [ ! -e "$dir/static_pub/$stale" ] || die "prune-static.sh n'a pas supprimé le fichier haché obsolète."
  [ -e "$dir/static_pub/$avatar_lookalike" ] || die "prune-static.sh a supprimé un fichier de images/avatars/ !"
  [ -s "$dir/static_pub/$(sed -n 's/.*Statique haché présent : //p' "$LOGS/update-pg$v.log" | head -n 1)" ] || die "prune-static.sh a supprimé le css/style.css courant."
  r "- \`deploy/prune-static.sh\` : fichier haché obsolète signalé par \`--dry-run\` (rien supprimé), puis supprimé ; fichier au nom haché sous \`images/avatars/\` et statiques du manifeste courant intacts"

  # --- update.sh une seconde fois (idempotence) et --rollback sans image précédente
  log "Second passage de update.sh (idempotence) et --rollback sans image précédente"
  "$REPO/deploy/update.sh" "${update_args[@]}" > "$LOGS/update-second-pg$v.log" 2>&1 || { cat "$LOGS/update-second-pg$v.log"; die "le second update.sh a échoué."; }
  grep -q 'No migrations to apply' "$LOGS/update-second-pg$v.log" || die "le second update.sh a rejoué des migrations."
  if "$REPO/deploy/update.sh" --rollback --yes > "$LOGS/rollback-pg$v.log" 2>&1; then die "--rollback aurait dû échouer sans image précédente."; fi
  grep -q 'aucune image précédente' "$LOGS/rollback-pg$v.log" || { cat "$LOGS/rollback-pg$v.log"; die "message de --rollback inattendu."; }
  r ""
  r "- Second \`update.sh\` : succès, aucune migration rejouée (idempotent) ; \`--rollback\` sans image précédente : refus explicite"
  [ "$(find "$dir/backups" -name 'lexpage-*.dump' | wc -l)" = "2" ] || die "le second update.sh aurait dû produire une seconde sauvegarde."

  # backup.sh lancé SEUL (comme le timer systemd quotidien) : sans LEXPAGE_IMAGE, que compose.prod.yaml exige pour tout
  # le fichier, et depuis un répertoire quelconque. Il doit réussir par le réseau du compose.
  log "deploy/backup.sh lancé seul (timer systemd)"
  sleep 1   # les noms de fichiers sont horodatés à la seconde
  (cd / && env -u LEXPAGE_IMAGE "$REPO/deploy/backup.sh" --keep 5 > "$LOGS/backup-alone-pg$v.log" 2>&1) \
    || { cat "$LOGS/backup-alone-pg$v.log"; die "deploy/backup.sh lancé seul a échoué."; }
  [ "$(find "$dir/backups" -name 'lexpage-*.dump' | wc -l)" = "3" ] || die "backup.sh lancé seul aurait dû produire une troisième sauvegarde."
  if grep -q "$APP_PW" "$LOGS/backup-alone-pg$v.log" "$LOGS/update-pg$v.log"; then die "le mot de passe apparaît dans les journaux de sauvegarde."; fi
  r "- \`deploy/backup.sh\` lancé seul, sans \`LEXPAGE_IMAGE\` (comme le timer systemd) : succès ; mot de passe absent des journaux"

  r ""
  r "## RÉSULTAT : SUCCÈS"
  log "PostgreSQL $v : répétition réussie, rapport dans $REPORT"
}

# --- Orchestration ------------------------------------------------------------------------------------------------

if [ "$STAGE" = "old" ] || [ "$STAGE" = "all" ]; then
  stage_old
fi
if [ "$STAGE" = "new" ] || [ "$STAGE" = "all" ]; then
  [ -s "$OLD_DUMP" ] || die "dump introuvable : $OLD_DUMP"
  [ -n "$DUMP" ] || [ -s "$WORKDIR/old.counts.tsv" ] || die "old.counts.tsv introuvable dans $WORKDIR (étape old non exécutée ?)."
  for v in $TARGETS; do
    stage_new_target "$v"
    # Libère les ports et la mémoire avant la version suivante.
    if [ "$KEEP" != 1 ]; then
      (cd "$REPO/deploy" && LEXPAGE_IMAGE="lexpage:cleanup" docker compose -f compose.prod.yaml down -v --remove-orphans >/dev/null 2>&1) || true
      docker rm -f "lexrehearsal-pg$v" >/dev/null 2>&1 || true
    fi
  done
fi
