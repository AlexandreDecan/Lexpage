#!/usr/bin/env bash
# Smoke test de l'image de production : PostgreSQL 19 + Redis 7 sur un réseau Docker dédié,
# migrations, page d'accueil (HTTP 200) et présence d'un fichier statique haché.
# Usage : smoke-test-docker.sh <image>
# Toutes les valeurs ci-dessous sont factices et ne servent qu'à ce test.
set -euo pipefail

IMAGE="${1:?usage: $0 <image>}"
SUFFIX="$$"
NETWORK="lexpage-smoke-${SUFFIX}"
DB="lexpage-smoke-db-${SUFFIX}"
REDIS="lexpage-smoke-redis-${SUFFIX}"
WEB="lexpage-smoke-web-${SUFFIX}"
HOST_PORT="${SMOKE_PORT:-18000}"

cleanup() {
  status=$?
  if [ "$status" -ne 0 ]; then
    echo "::group::Journaux du conteneur web"
    docker logs "$WEB" 2>&1 || true
    echo "::endgroup::"
  fi
  docker rm -f "$WEB" "$DB" "$REDIS" >/dev/null 2>&1 || true
  docker network rm "$NETWORK" >/dev/null 2>&1 || true
  exit "$status"
}
trap cleanup EXIT

ENV_ARGS=(
  -e DJANGO_SETTINGS_MODULE=settings_production
  -e DJANGO_SECRET_KEY=smoke-test-only-secret-key-0123456789-abcdefghijklmnopqrstuvwxyz
  -e DJANGO_ALLOWED_HOSTS=localhost
  -e DJANGO_CSRF_TRUSTED_ORIGINS=https://localhost
  -e POSTGRES_DB=appdb
  -e POSTGRES_USER=postgres
  -e POSTGRES_PASSWORD=smoke-password
  -e "POSTGRES_HOST=${DB}"
  -e "REDIS_LOCATION=${REDIS}:6379"
  # Les deux clés reCAPTCHA sont obligatoires en production (valeurs factices : aucun appel à Google dans ce test).
  -e RECAPTCHA_PUBLIC_KEY=smoke-public
  -e RECAPTCHA_PRIVATE_KEY=smoke-private
)

echo "Création du réseau et des services"
docker network create "$NETWORK" >/dev/null
docker run -d --name "$DB" --network "$NETWORK" \
  -e POSTGRES_DB=appdb -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=smoke-password \
  postgres:19 >/dev/null
docker run -d --name "$REDIS" --network "$NETWORK" redis:7 >/dev/null

echo "Attente de PostgreSQL et Redis"
for _ in $(seq 1 60); do
  if docker exec "$DB" pg_isready -U postgres -d appdb >/dev/null 2>&1 \
    && [ "$(docker exec "$REDIS" redis-cli ping 2>/dev/null)" = "PONG" ]; then
    break
  fi
  sleep 1
done
docker exec "$DB" pg_isready -U postgres -d appdb
# L'image officielle redémarre PostgreSQL après l'initialisation : on laisse la base se stabiliser.
sleep 3
docker exec "$DB" pg_isready -U postgres -d appdb

echo "Vérifications de déploiement Django"
docker run --rm --network "$NETWORK" "${ENV_ARGS[@]}" "$IMAGE" \
  python manage.py check --deploy --fail-level ERROR

echo "Migrations"
docker run --rm --network "$NETWORK" "${ENV_ARGS[@]}" "$IMAGE" python manage.py migrate --noinput

echo "Démarrage de l'image de production"
docker run -d --name "$WEB" --network "$NETWORK" -p "127.0.0.1:${HOST_PORT}:8000" \
  "${ENV_ARGS[@]}" -e GUNICORN_WORKERS=2 "$IMAGE" >/dev/null

code=000
for _ in $(seq 1 60); do
  code="$(curl -s -o /dev/null -w '%{http_code}' -H 'Host: localhost' "http://127.0.0.1:${HOST_PORT}/" || true)"
  [ "$code" = "200" ] && break
  sleep 1
done
echo "GET / -> HTTP ${code}"
[ "$code" = "200" ] || { echo "La page d'accueil ne répond pas 200" >&2; exit 1; }

code="$(curl -s -o /dev/null -w '%{http_code}' -H 'Host: localhost' "http://127.0.0.1:${HOST_PORT}/posts/archives/2026/12/")"
echo "GET /posts/archives/2026/12/ -> HTTP ${code}"
[ "$code" = "200" ] || { echo "La liste des billets (archives) ne répond pas 200" >&2; exit 1; }

# L'image ne sert pas les statiques elle-même (pas de WhiteNoise) : le reverse proxy doit servir
# /app/app/static_pub. On vérifie donc la présence, dans ce répertoire, d'un fichier haché listé
# par le manifeste (ManifestStaticFilesStorage).
echo "Vérification d'un fichier statique haché"
hashed="$(docker exec "$WEB" python -c "
import json
paths = json.load(open('/app/app/static_pub/staticfiles.json'))['paths']
print(paths['css/style.css'])
")"
echo "css/style.css -> ${hashed}"
case "$hashed" in
  css/style.?*.css) ;;
  *) echo "Le fichier statique n'est pas haché : ${hashed}" >&2; exit 1 ;;
esac
docker exec "$WEB" test -s "/app/app/static_pub/${hashed}"

echo "Smoke test réussi"
