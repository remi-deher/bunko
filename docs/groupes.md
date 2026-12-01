# Séries sur plusieurs sources (groupes)

Relier les fiches d'une même série présente sur plusieurs sites.

Une même série peut exister sur Mangas Origines et sur EpsilonSoft. Un **groupe** relie ces fiches (une par source, deux ou davantage) sans rien fusionner : chaque fiche garde son URL, ses chapitres, ses fichiers et ses tâches, et dissocier ne supprime rien.

- **Rassembler** : depuis la bibliothèque (« Même série sur EpsilonSoft ? Rassembler », proposé seulement quand les titres sont identiques et sans ambiguïté, une fois ignorés la casse, les accents, la ponctuation, l'article initial et les mentions « (VF) », « [Manga] »… ; « Ma série » et « Ma série (Remake) » restent deux séries, il n'y a aucun rapprochement flou) ou depuis une fiche (« Rassembler avec une fiche… », y compris pour des titres différents). Toujours confirmé par vous, jamais automatique. « Dissocier » est sur la fiche unifiée.
- **Fiche unifiée** (`#/groupe/<id>`, `GET /api/group/detail`) : chapitres = union des deux listes (un même numéro écrit « 12 », « 012 » ou « 12.0 » est un seul chapitre ; « 12.5 » et « 12.50 » aussi), pastilles `MO`/`EPS` de disponibilité, un chapitre est « téléchargé » s'il l'est sur l'une des sources, progression de lecture et chapitres lus agrégés, livres des deux sources. Le lecteur et les téléchargements utilisent la fiche qui détient réellement le fichier.
- **Téléchargement réparti** (`POST /api/jobs` avec `group`) : chaque chapitre est pris sur la **source préférée** ; s'il y manque, sur l'autre (repli, signalé dans le résumé). Un chapitre déjà téléchargé est ignoré, sauf si vous cochez « Refaire… » : il est alors pris sur une source qui ne l'a pas encore. Un chapitre déjà dans une tâche active est toujours ignoré. Un job est créé par source (même `batch`, affiché lié dans Téléchargements) : « un seul livre » ou « plusieurs livres » donnent donc un livre **par source**.
- **Chapitres manquants** : sur la fiche unifiée, « Télécharger les N chapitres manquants » envoie en un clic tout ce qui n'existe encore sur aucune source (par exemple les chapitres d'EpsilonSoft absents de Mangas Origines), avec les réglages courants ; la répartition par source est indiquée avant le clic.
- **Ordre des sources** : choisir une source préférée la place en tête ; l'ancienne devient le premier repli, et ainsi de suite (`series_groups.priority`, `order` dans `GET /api/group/detail`). Avec trois sources ou plus, le repli suit donc cet ordre.
- **Suivi automatique** : un nouveau chapitre repéré sur l'une des sources est téléchargé une seule fois ; il est ignoré quand l'autre source le signale à son tour.
- **Actualiser** met à jour chaque source l'une après l'autre ; si l'une échoue (vérification Cloudflare), l'autre est quand même actualisée et la liste de la première est conservée.
- La recherche renvoie directement vers la fiche unifiée pour une série déjà groupée.

Tables : `series_groups(id, title, preferred, priority, created)`, colonnes `series.group_id` et `jobs.batch` (ajoutées automatiquement, sans toucher aux données existantes).
