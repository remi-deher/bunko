#!/bin/sh
# Prépare les dossiers puis abandonne les droits root au profit de PUID:PGID (comme les images LinuxServer).
# Lancé avec `--user` ou `user:`, le conteneur n'est pas root : rien n'est changé, les dossiers montés doivent déjà convenir.
set -eu

PUID="${PUID:-568}"
PGID="${PGID:-568}"

if [ "$(id -u)" != 0 ]; then
  exec "$@"
fi

mkdir -p "$MANGA_DATA" "$MANGA_LIBRARY_DIR" "$HOME"

# Données de l'application et dossier personnel : toujours à l'utilisateur choisi. Tout fichier de /data qui ne lui
# appartient pas (ancienne version, changement de PUID) est repris, et pas seulement le dossier lui-même : un profil du
# navigateur laissé à un autre utilisateur empêche Chrome de démarrer (« Failed to connect to Chrome URL »).
chown "$PUID:$PGID" "$HOME"
find "$MANGA_DATA" \( ! -user "$PUID" -o ! -group "$PGID" \) -exec chown -h "$PUID:$PGID" {} +

# La bibliothèque peut être énorme et partagée avec d'autres applications : jamais modifiée sans demande explicite.
if [ "${BUNKO_CHOWN_LIBRARY:-0}" = 1 ] && [ "$(stat -c '%u:%g' "$MANGA_LIBRARY_DIR")" != "$PUID:$PGID" ]; then
  chown -R "$PUID:$PGID" "$MANGA_LIBRARY_DIR"
fi

if [ "$PUID" = 0 ]; then
  echo "Bunko : exécution en root (PUID=0) ; déconseillé." >&2
  exec "$@"
fi

if ! setpriv --reuid="$PUID" --regid="$PGID" --clear-groups test -w "$MANGA_LIBRARY_DIR"; then
  echo "Bunko : l'utilisateur $PUID:$PGID ne peut pas écrire dans $MANGA_LIBRARY_DIR." >&2
  echo "  Donnez-lui les droits sur le dossier monté, changez PUID/PGID, ou ajoutez BUNKO_CHOWN_LIBRARY=1." >&2
  exit 1
fi

exec setpriv --reuid="$PUID" --regid="$PGID" --clear-groups "$@"
