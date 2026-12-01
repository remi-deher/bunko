# Ajouter une source (site)

Chaque site est un module de `src/bunko/sources/`.

Chaque site est un module de `src/bunko/sources/` qui hérite de `sources.base.Source` et s'enregistre avec `register(MaSource())` ; il est chargé automatiquement. Il décrit son identité (`id`, `name`, `short`, `hosts`, `slug_prefix`, `url_hint`), ses capacités déclaratives (`needs_browser`, `failure_cooldown`, `can_preview`) et implémente `parse_url`, `search`, `discover`, ainsi que le protocole d'acquisition adapté (`HttpImageSource` avec `chapter_image_urls` pour un site HTTP, ou `CustomChapterDownloader` avec `download_chapter` pour un site à navigateur — voir `src/bunko/sources/contracts.py`). Voir `src/bunko/sources/mangas_origines.py` (HTTP) et `src/bunko/sources/epsilonsoft/` (navigateur). Le paquet `sources` ne dépend pas de `download`, et la racine locale des mangas est configurable via `MANGA_LIBRARY_DIR`.

Groupes à plusieurs sources : `POST /api/groups` accepte 2 fiches ou plus (une par source) ; `POST /api/groups/{id}/members` en ajoute une, `DELETE /api/groups/{id}/members?url=…` en retire une (à deux fiches, on dissocie le groupe). Depuis la fiche unifiée : « Ajouter une fiche… » et « retirer » à côté de chaque source.

### Réutiliser un lecteur de chapitre

- Une source HTTP implémente `chapter_image_urls(page, content)` et renvoie les URL dans l’ordre de lecture. Le téléchargeur HTTP gère déjà la sauvegarde et la reprise.
- Pour un lecteur dont les balises `img` sont toutes présentes mais chargées au défilement, ouvrez le chapitre avec `BrowserSession.navigate`, puis appelez `bunko.readers.dom_image_urls(browser, selector)` avec un sélecteur propre aux planches. Passez la liste à `bunko.download.chapters.download_image_urls(folder, urls, referer=page)` si les fichiers sont accessibles au client HTTP. Cette stratégie attend des adresses HTTP(S) et un nombre fixe de planches.
- Pour des canvas, fournissez les nœuds dans l’ordre de lecture à `bunko.readers.save_canvas_pages(browser, folder, nodes, progress=progress)`. EpsilonSoft les sélectionne avec `wait_for_canvas_group(browser)`, adapté aux lecteurs présentant un seul groupe de canvas.
- Pour un autre format de lecteur, `bunko.download.pages.save_pages(folder, pages, read_page, progress=progress)` appelle `read_page(page)` pour obtenir les octets de chaque planche manquante. Les trois parcours partagent la numérotation, la validation des fichiers existants, l’écriture atomique et les événements de progression.
