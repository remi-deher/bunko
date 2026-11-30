# Déploiement

Docker Compose, TrueNAS SCALE et proxy HTTPS.

## Docker Compose

Voir le « Démarrage rapide » du [README](../README.md). Pour construire l'image depuis les sources : `docker compose up -d --build` (ou `./scripts/start.sh`, qui crée un `.env` avec votre uid/gid). Les réglages se font dans `.env` (modèle : [`.env.example`](../.env.example)).

## Dossiers supplémentaires

Chaque bibliothèque supplémentaire a besoin d'un dossier monté dans le conteneur, accessible en écriture à `PUID:PGID` : voir [Bibliothèques](bibliotheques.md#docker). Sur TrueNAS, ajoutez un volume (dataset) par dossier dans l'application, puis choisissez-le dans l'explorateur.

## Derrière un proxy HTTPS

Placez Bunko derrière un proxy (Caddy, Traefik, nginx…) et réglez :

- `BUNKO_COOKIE_SECURE=1` pour que le cookie de session ne circule qu'en HTTPS ;
- `FORWARDED_ALLOW_IPS` sur l'adresse du proxy, pour que la limitation des essais de connexion voie la vraie adresse du client.

## Déploiement sur TrueNAS SCALE

`deploy/truenas/compose.yaml` se colle dans Apps → Custom App → Install via YAML. Adaptez `PUID`/`PGID` et les deux chemins de datasets, et choisissez un tag de version plutôt que `latest`. Mot de passe : ouvrez l'application juste après l'installation pour le choisir dans l'assistant, ou définissez `BUNKO_PASSWORD`.

## Contrôle de l'image

`scripts/smoke-test.sh <image>` démarre une image et vérifie la santé, le refus sans session, la connexion et le propriétaire de la base (exécuté par la CI sur les deux variantes).
