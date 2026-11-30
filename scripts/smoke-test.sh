#!/bin/sh
# Démarre l'image donnée et vérifie : santé, accès refusé sans session, connexion, écriture dans les volumes montés.
# Usage : scripts/smoke-test.sh <image>
set -eu
IMAGE="${1:?image à tester}"
NAME="bunko-smoke-$$"
WORK="$(mktemp -d)"
PASSWORD="essai-de-demarrage"
PUID_TEST=4242
trap 'docker rm -f "$NAME" >/dev/null 2>&1 || true; docker run --rm -v "$WORK:/w" --entrypoint sh "$IMAGE" -c "rm -rf /w/* /w/.[!.]*" >/dev/null 2>&1 || true; rm -rf "$WORK"' EXIT

mkdir -p "$WORK/data" "$WORK/library"
docker run -d --name "$NAME" -p 127.0.0.1:0:8000 -e PUID=$PUID_TEST -e PGID=$PUID_TEST -e BUNKO_PASSWORD="$PASSWORD" -e BUNKO_CHOWN_LIBRARY=1 \
  -v "$WORK/data:/data" -v "$WORK/library:/library" "$IMAGE" >/dev/null
PORT=$(docker port "$NAME" 8000/tcp | head -n1 | sed 's/.*://')
BASE="http://127.0.0.1:$PORT"

for _ in $(seq 1 60); do
  [ "$(curl -s -o /dev/null -w '%{http_code}' "$BASE/healthz" || true)" = 200 ] && break
  sleep 1
done
[ "$(curl -s -o /dev/null -w '%{http_code}' "$BASE/healthz")" = 200 ] || { docker logs "$NAME"; echo "healthz KO" >&2; exit 1; }

code=$(curl -s -o /dev/null -w '%{http_code}' "$BASE/api/state")
[ "$code" = 401 ] || { echo "attendu 401 sans session, obtenu $code" >&2; exit 1; }
code=$(curl -s -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' -d '{"password":"faux-mot-de-passe"}' "$BASE/api/auth/login")
[ "$code" = 401 ] || { echo "mauvais mot de passe : attendu 401, obtenu $code" >&2; exit 1; }
curl -s -c "$WORK/cookies" -o /dev/null -H 'Content-Type: application/json' -d "{\"password\":\"$PASSWORD\"}" "$BASE/api/auth/login"
code=$(curl -s -b "$WORK/cookies" -o /dev/null -w '%{http_code}' "$BASE/api/state")
[ "$code" = 200 ] || { docker logs "$NAME"; echo "attendu 200 après connexion, obtenu $code" >&2; exit 1; }

owner=$(docker exec "$NAME" stat -c '%u:%g' /data/bibliotheque.sqlite3)
[ "$owner" = "$PUID_TEST:$PUID_TEST" ] || { echo "propriétaire de la base : $owner (attendu $PUID_TEST:$PUID_TEST)" >&2; exit 1; }
[ "$(docker inspect --format '{{.State.Health.Status}}' "$NAME")" != unhealthy ] || { echo "conteneur unhealthy" >&2; exit 1; }
echo "OK : $IMAGE"
