# Ajouter une source (site)

Chaque site est un module de `src/bunko/sources/`.

Chaque site est un module de `src/bunko/sources/` qui hérite de `sources.base.Source` et s'enregistre avec `register(MaSource())` ; il est chargé automatiquement. Il décrit son identité (`id`, `name`, `short`, `hosts`, `slug_prefix`, `url_hint`), ses capacités déclaratives (`needs_browser`, `failure_cooldown`, `can_preview`) et implémente `parse_url`, `search`, `discover`, ainsi que le protocole d'acquisition adapté (`HttpImageSource` avec `chapter_image_urls` pour un site HTTP, ou `CustomChapterDownloader` avec `download_chapter` pour un site à navigateur — voir `src/bunko/sources/contracts.py`). Voir `src/bunko/sources/mangas_origines.py` (HTTP) et `src/bunko/sources/epsilonsoft/` (navigateur). Le paquet `sources` ne dépend pas de `download`, et la racine locale des mangas est configurable via `MANGA_LIBRARY_DIR`.

Groupes à plusieurs sources : `POST /api/groups` accepte 2 fiches ou plus (une par source) ; `POST /api/groups/{id}/members` en ajoute une, `DELETE /api/groups/{id}/members?url=…` en retire une (à deux fiches, on dissocie le groupe). Depuis la fiche unifiée : « Ajouter une fiche… » et « retirer » à côté de chaque source.
