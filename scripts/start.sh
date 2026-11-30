#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
mkdir -p data "$HOME/Mangas" "$HOME/Overgeared" "$HOME/Overgeared-livres"
if docker container inspect rayon >/dev/null 2>&1; then
  image=$(docker inspect --format '{{.Config.Image}}' rayon)
  if [ "$image" != rayon-local ]; then
    echo "Un autre conteneur nommé rayon existe déjà ; choisissez un autre nom." >&2
    exit 1
  fi
  docker start rayon >/dev/null
  printf 'Rayon : http://127.0.0.1:8000\n'
  exit 0
fi
docker build -t rayon-local .
docker run -d --name rayon --restart unless-stopped --user "$(id -u):$(id -g)" --shm-size 1g -p 127.0.0.1:8000:8000 \
  -v "$PWD/data:/data" -v "$HOME/Mangas:/home/manga/Mangas" \
  -v "$HOME/Overgeared:/home/manga/Overgeared" -v "$HOME/Overgeared-livres:/home/manga/Overgeared-livres" \
  -v "$HOME/.local/share/mangas-origines/bibliotheque.json:/import/bibliotheque.json:ro" \
  -e MANGA_IMPORT_LIBRARY=/import/bibliotheque.json rayon-local
printf '\nRayon : http://127.0.0.1:8000\n'
