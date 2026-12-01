# Ajouter une source (site)

Chaque site est un module de `src/bunko/sources/`.

Chaque site est un module de `src/bunko/sources/` qui hérite de `sources.base.Source` et s'enregistre avec `register(MaSource())` ; il est chargé automatiquement. Il décrit son identité (`id`, `name`, `short`, `hosts`, `slug_prefix`, `url_hint`), ses capacités déclaratives (`needs_browser`, `failure_cooldown`, `can_preview`) et implémente `parse_url`, `search`, `discover`, ainsi que le protocole d'acquisition adapté (`HttpImageSource` avec `chapter_image_urls` pour un site HTTP, ou `CustomChapterDownloader` avec `download_chapter` pour un site à navigateur — voir `src/bunko/sources/contracts.py`). Voir `src/bunko/sources/mangas_origines.py` (HTTP), `src/bunko/sources/sushiscan.py` (HTTP, planches dans un JSON du lecteur), `src/bunko/sources/mangadex.py` (API JSON : `CustomChapterDownloader` sans navigateur, qui réutilise `download_image_urls`) et `src/bunko/sources/epsilonsoft/` (navigateur). Le paquet `sources` ne dépend pas de `download`, et la racine locale des mangas est configurable via `MANGA_LIBRARY_DIR`.

Groupes à plusieurs sources : `POST /api/groups` accepte 2 fiches ou plus (une par source) ; `POST /api/groups/{id}/members` en ajoute une, `DELETE /api/groups/{id}/members?url=…` en retire une (à deux fiches, on dissocie le groupe). Depuis la fiche unifiée : « Ajouter une fiche… » et « retirer » à côté de chaque source.

### Images (couvertures et planches)

Beaucoup de sites refusent une image demandée sans `Referer`, ou avec le `User-Agent` d'un navigateur. Une source déclare ce qu'elle impose, et tout le reste passe par `bunko.image_fetch.fetch_image(url, page)` (téléchargement des planches, aperçu, copie des couvertures, proxy) :

- `image_hosts` : domaines (sous-domaines compris) qui servent ses images, à défaut `hosts` (MangaDex : `mangadex.org` et `mangadex.network`, pour ses couvertures et ses nœuds de planches). `sources.for_image_url(url)` retrouve la source d'une adresse ; une adresse d'un domaine inconnu est refusée par le proxy.
- `user_agent` : agent imposé par le site (MangaDex refuse ceux qui imitent un navigateur), `None` pour celui du projet.
- `image_referer(url, page)` : Referer envoyé, par défaut la page qui contient l'image, sinon l'accueil du site. À surcharger si un site veut autre chose.

Les couvertures distantes sont affichées par le proxy `GET /api/cover/<clé>` (voir [Utilisation](utilisation.md)) : `covers.proxy_url` convertit l'adresse fournie par une source en clé, et seules les adresses d'un domaine d'images de source reçoivent une clé. Une source n'a donc plus à appeler `http.fetch` pour une image, ni à connaître les autres sources. `http.fetch` n'a plus de cas particulier par site.

### Volumes

Une source dont les séries publient aussi des volumes (tomes entiers), en plus ou à la place de chapitres, implémente `sources.contracts.VolumeCapableSource` : `discover_volumes(series_url, pause, progress)` renvoie `{numéro de volume: adresse de la page de lecture}` avec les **numéros réels** du site (le volume 3 est `Decimal(3)`). Son `discover` ne renvoie alors que les chapitres, éventuellement aucun pour une série qui n'a que des volumes ; elle ne lève une erreur que si la série n'a ni chapitre ni volume.

C'est `sources.discover` qui range les volumes parmi les chapitres, sous la clé `bunko.naming.volume_key(n)` (`10000 + n`) : les deux numérotations ne se heurtent jamais, deux sources qui exposent le volume 3 le rangent sous la même clé (donc se regroupent), et le reste de l'application ne manipule toujours que des nombres. La source n'a rien d'autre à faire : une page de volume est une page de lecture, qui se télécharge par `HttpImageSource` ou `CustomChapterDownloader` comme un chapitre. Le nom de fichier (`volume-003`), le titre (« Volume 3 », `bunko.naming.unit_title`) et l'affichage (`frontend/src/lib/logic.js`) en découlent. Une source expose des volumes en implémentant `discover_volumes` ; ses chapitres, eux, restent sous `10000`.

Voir `sources/sushiscan.py` et `sources/mangas_origines.py`, qui lisent chapitres et volumes dans la même page et ne la téléchargent qu'une fois.

### Réutiliser un lecteur de chapitre

- Une source HTTP implémente `chapter_image_urls(page, content)` et renvoie les URL dans l’ordre de lecture. Le téléchargeur HTTP gère déjà la sauvegarde et la reprise.
- Pour un lecteur dont les balises `img` sont toutes présentes mais chargées au défilement, ouvrez le chapitre avec `BrowserSession.navigate`, puis appelez `bunko.readers.dom_image_urls(browser, selector)` avec un sélecteur propre aux planches. Passez la liste à `bunko.download.chapters.download_image_urls(folder, urls, referer=page)` si les fichiers sont accessibles au client HTTP. Cette stratégie attend des adresses HTTP(S) et un nombre fixe de planches.
- Pour des canvas, fournissez les nœuds dans l’ordre de lecture à `bunko.readers.save_canvas_pages(browser, folder, nodes, progress=progress)`. EpsilonSoft les sélectionne avec `wait_for_canvas_group(browser)`, adapté aux lecteurs présentant un seul groupe de canvas. Si le site déchiffre les planches puis les dessine sur un canevas illisible (`toDataURL` refusé), appelez `arm_decoded_images` avant la navigation, puis `collect_decoded_images` : les octets passés à `createImageBitmap` sont lus directement. La capture du canevas reste le recours si aucun fichier n’est intercepté.
- Pour un autre format de lecteur, `bunko.download.pages.save_pages(folder, pages, read_page, progress=progress)` appelle `read_page(page)` pour obtenir les octets de chaque planche manquante. Les trois parcours partagent la numérotation, la validation des fichiers existants, l’écriture atomique et les événements de progression.
