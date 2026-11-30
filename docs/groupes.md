# Séries sur plusieurs sources (groupes)

Relier les fiches d'une même série présente sur plusieurs sites.

Une même série peut exister sur Mangas Origines et sur EpsilonSoft. Un **groupe** relie ces fiches (une par source, deux ou davantage) sans rien fusionner : chaque fiche garde son URL, ses chapitres, ses fichiers et ses tâches, et dissocier ne supprime rien.

- **Rassembler** : depuis la bibliothèque (« Même série sur EpsilonSoft ? Rassembler », proposé seulement quand les titres sont strictement identiques et sans ambiguïté) ou depuis une fiche (« Rassembler avec une fiche… », y compris pour des titres différents). Toujours confirmé par vous, jamais automatique. « Dissocier » est sur la fiche unifiée.
- **Fiche unifiée** (`#/groupe/<id>`, `GET /api/group/detail`) : chapitres = union des deux listes, pastilles `MO`/`EPS` de disponibilité, un chapitre est « téléchargé » s'il l'est sur l'une des sources, progression de lecture et chapitres lus agrégés, livres des deux sources. Le lecteur et les téléchargements utilisent la fiche qui détient réellement le fichier.
- **Téléchargement réparti** (`POST /api/jobs` avec `group`) : chaque chapitre est pris sur la **source préférée** ; s'il y manque, sur l'autre (repli, signalé dans le résumé). Un chapitre déjà téléchargé est ignoré, sauf si vous cochez « Refaire… » : il est alors pris sur une source qui ne l'a pas encore. Un chapitre déjà dans une tâche active est toujours ignoré. Un job est créé par source (même `batch`, affiché lié dans Téléchargements) : « un seul livre » ou « plusieurs livres » donnent donc un livre **par source**.
- **Actualiser** met à jour chaque source l'une après l'autre ; si l'une échoue (vérification Cloudflare), l'autre est quand même actualisée et la liste de la première est conservée.
- La recherche renvoie directement vers la fiche unifiée pour une série déjà groupée.

Tables : `series_groups(id, title, preferred, created)`, colonnes `series.group_id` et `jobs.batch` (ajoutées automatiquement, sans toucher aux données existantes).
