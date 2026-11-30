#!/bin/sh
# Lance Bunko en local : Docker Compose si disponible, sinon `docker run` avec les mêmes réglages.
set -eu
cd "$(dirname "$0")/.."
[ -f .env ] || printf 'PUID=%s\nPGID=%s\n' "$(id -u)" "$(id -g)" > .env
set -a
. ./.env
set +a

if docker compose version >/dev/null 2>&1; then
  docker compose up -d --build
else
  docker build -t bunko-local .
  docker rm -f bunko >/dev/null 2>&1 || true
  mkdir -p "${BUNKO_DATA_DIR:-./data}" "${BUNKO_LIBRARY_DIR:-./library}"
  docker run -d --name bunko --init --restart unless-stopped --shm-size 1g \
    -p "${BUNKO_BIND:-127.0.0.1}:${BUNKO_PORT:-8000}:8000" \
    -e PUID="${PUID:-1000}" -e PGID="${PGID:-1000}" -e BUNKO_PASSWORD="${BUNKO_PASSWORD:-}" \
    -v "$(cd "${BUNKO_DATA_DIR:-./data}" && pwd):/data" -v "$(cd "${BUNKO_LIBRARY_DIR:-./library}" && pwd):/library" \
    bunko-local >/dev/null
fi
printf '\nBunko : http://127.0.0.1:%s\n' "${BUNKO_PORT:-8000}"
printf 'Mot de passe : BUNKO_PASSWORD du fichier .env, sinon choisissez-le maintenant dans l’assistant qui s’ouvre au premier accès.\n'
