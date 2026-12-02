# Ajouter une source (site)

Chaque site est un module de `src/bunko/sources/` qui hérite de `sources.base.Source` et s'enregistre avec `register(MaSource())` ; il est chargé automatiquement. Il décrit son identité (`id`, `name`, `short`, `hosts`, `slug_prefix`, `url_hint`), son comportement (`needs_browser` : navigateur persistant et préchauffe ; `failure_cooldown` : délai après des échecs) et implémente `parse_url`, `search` et `discover(series_url, pause, progress, stop)` (`stop()` vrai : interrompre une découverte longue).

Ses autres capacités sont les protocoles de `src/bunko/sources/contracts.py` qu'elle implémente ; rien n'est déclaré en double (`can_preview`, exposé à l'interface, en est déduit) :

| Protocole | Méthode | Sert à |
| --- | --- | --- |
| `ChapterImagesSource` | `chapter_images(page, pause)` | adresses des planches d'un chapitre : téléchargement **et** aperçu (cas général) |
| `CustomChapterDownloader` | `download_chapter(label, page, root, pause, …)` | site dont les images ne s'obtiennent pas par leur adresse (capture dans un navigateur) ; prioritaire |
| `CapturePreviewSource` | `preview_capture(page, folder)` | aperçu capturé dans le navigateur de la source |
| `VolumeCapableSource` | `discover_volumes(series_url, pause, progress)` | volumes (tomes) en plus des chapitres, voir plus bas |
| `BrowserImageSource` | `browser_image(url, max_bytes)` | images que seul le navigateur de la source peut lire, voir plus bas |

Voir `src/bunko/sources/mangas_origines.py` (HTTP) et `src/bunko/sources/sushiscan.py` (HTTP, planches dans un JSON du lecteur), construites sur `sources.web.HttpSource` (voir plus bas), `src/bunko/sources/mangadex.py` (API JSON : `chapter_images` lit l'API `at-home`) et `src/bunko/sources/epsilonsoft/` (navigateur : `CustomChapterDownloader` et `CapturePreviewSource`). Le paquet `sources` ne dépend pas de `download`, et la racine locale des mangas est configurable via `MANGA_LIBRARY_DIR`.

**Erreurs.** `http.fetch` lève `http.FetchError` et ses cas `AccessDenied` (HTTP 403 : le téléchargement s'arrête au lieu d'essayer les chapitres suivants, et une image refusée n'est jamais ignorée) et `RemoteNotFound` (HTTP 404 : une nouvelle découverte est tentée une fois). Une source qui lit ses pages autrement (navigateur, API) lève les mêmes exceptions pour obtenir le même traitement ; elles héritent de `RuntimeError`, et `http.caused_by` les retrouve même enveloppées (`raise … from …`). Aucune décision ne se prend sur le texte d'un message.

Groupes à plusieurs sources : `POST /api/groups` accepte 2 fiches ou plus (une par source) ; `POST /api/groups/{id}/members` en ajoute une, `DELETE /api/groups/{id}/members?url=…` en retire une (à deux fiches, on dissocie le groupe). Depuis la fiche unifiée : « Ajouter une fiche… » et « retirer » à côté de chaque source.

### Sources HTML en HTTP simple : `HttpSource`

Pour un site dont les pages sont du HTML lu sans navigateur, hériter de `sources.web.HttpSource` évite de réécrire la lecture des pages. La source ne décrit plus que ce qui est propre au site :

- `parse_url`, `search` (la page de résultats est propre à chaque site) ;
- `parse_listing(series_url, page)` → `(chapitres, volumes)`, chacun `{numéro: adresse}` (l'un ou l'autre peut être vide) ;
- `chapter_image_urls(page, content)` : les planches d'une page de chapitre ou de volume ;
- des réglages déclaratifs : `image_path_prefix` (chemin des planches du site), `meta_h1_class` (classe du `<h1>` qui porte le titre), `meta_title_suffix` (suffixe de site à retirer d'`og:title`), `listing_ttl` (durée du cache de la liste, 60 s).

La base fournit `discover`, `discover_volumes` (une seule lecture de la page pour les deux, mise en cache), `meta` (titre et couverture), `chapter_images` (lecture de la page du chapitre puis `chapter_image_urls` : téléchargement et aperçu) et `accepts_image(url)` (HTTPS, domaine d'images de la source, `image_path_prefix`, extension d'image). `sources.web` expose aussi `fetch_page` (lecture d'une page HTML), `lazy_src` (adresse d'une image chargée au défilement), `on_site` et `PageMeta`. Une source qui n'a pas de volumes renvoie simplement `{}` pour eux. Voir `sources/mangas_origines.py` et `sources/sushiscan.py` : il ne leur reste que leur recherche, la lecture de leurs pages de série et de chapitre, et leurs réglages.

### Images (couvertures et planches)

Beaucoup de sites refusent une image demandée sans `Referer`, ou avec le `User-Agent` d'un navigateur. Une source déclare ce qu'elle impose, et tout le reste passe par `bunko.image_fetch.fetch_image(url, page)` (téléchargement des planches, aperçu, copie des couvertures, proxy) :

- `image_hosts` : domaines (sous-domaines compris) qui servent ses images, à défaut `hosts` (MangaDex : `mangadex.org` et `mangadex.network`, pour ses couvertures et ses nœuds de planches). `sources.for_image_url(url)` retrouve la source d'une adresse ; une adresse d'un domaine inconnu est refusée par le proxy.
- `user_agent` : agent imposé par le site (MangaDex refuse ceux qui imitent un navigateur), `None` pour celui du projet.
- `image_referer(url, page)` : Referer envoyé, par défaut la page qui contient l'image, sinon l'accueil du site. À surcharger si un site veut autre chose.

Les couvertures distantes sont affichées par le proxy `GET /api/cover/<clé>` (voir [Utilisation](utilisation.md)) : `covers.proxy_url` convertit l'adresse fournie par une source en clé, et seules les adresses d'un domaine d'images de source reçoivent une clé. Une source n'a donc plus à appeler `http.fetch` pour une image, ni à connaître les autres sources.

**Image lisible seulement par le navigateur** (`BrowserImageSource`, `browser_image(url, max_bytes)`) : EpsilonSoft refuse le serveur (Cloudflare, 403) mais pas le navigateur qui a passé sa vérification. `fetch_image` y passe alors à la place de la requête HTTP : `browser.pool.fetch_image` envoie la commande `image` au navigateur persistant de la source (un fichier temporaire porte l'image, pas le canal de messages), qui lance un `fetch` depuis une page du site et relit le résultat (`run_js` n'attend pas les promesses). L'adresse doit être en HTTPS sur le domaine d'images de la source, et elle est passée à la page encodée en JSON. `http.fetch` n'a plus de cas particulier par site.

### Volumes

Une source dont les séries publient aussi des volumes (tomes entiers), en plus ou à la place de chapitres, implémente `sources.contracts.VolumeCapableSource` : `discover_volumes(series_url, pause, progress)` renvoie `{numéro de volume: adresse de la page de lecture}` avec les **numéros réels** du site (le volume 3 est `Decimal(3)`). Son `discover` ne renvoie alors que les chapitres, éventuellement aucun pour une série qui n'a que des volumes ; elle ne lève une erreur que si la série n'a ni chapitre ni volume.

C'est `sources.discover` qui range les volumes parmi les chapitres, sous la clé `bunko.naming.volume_key(n)` (`10000 + n`) : les deux numérotations ne se heurtent jamais, deux sources qui exposent le volume 3 le rangent sous la même clé (donc se regroupent), et le reste de l'application ne manipule toujours que des nombres. La source n'a rien d'autre à faire : une page de volume est une page de lecture, qui se télécharge par `ChapterImagesSource` ou `CustomChapterDownloader` comme un chapitre. Le nom de fichier (`volume-003`), le titre (« Volume 3 », `bunko.naming.unit_title`) et l'affichage (`frontend/src/lib/logic.js`) en découlent. Une source expose des volumes en implémentant `discover_volumes` ; ses chapitres, eux, restent sous `10000`.

Voir `sources/sushiscan.py` et `sources/mangas_origines.py`, qui lisent chapitres et volumes dans la même page et ne la téléchargent qu'une fois.

### Réutiliser un lecteur de chapitre

- Une source qui connaît les adresses des planches implémente `chapter_images(page, pause)` (une source HTML hérite de `HttpSource` et n'écrit que `chapter_image_urls(page, content)`) et les renvoie dans l’ordre de lecture. Le téléchargeur gère déjà la récupération, la sauvegarde et la reprise ; l'aperçu utilise la même liste.
- Pour un lecteur dont les balises `img` sont toutes présentes mais chargées au défilement, ouvrez le chapitre avec `BrowserSession.navigate`, puis appelez `bunko.readers.dom_image_urls(browser, selector)` avec un sélecteur propre aux planches. Passez la liste à `bunko.download.chapters.download_image_urls(folder, urls, referer=page)` si les fichiers sont accessibles au client HTTP. Cette stratégie attend des adresses HTTP(S) et un nombre fixe de planches.
- Pour des canvas, fournissez les nœuds dans l’ordre de lecture à `bunko.readers.save_canvas_pages(browser, folder, nodes, progress=progress)`. EpsilonSoft les sélectionne avec `wait_for_canvas_group(browser)`, adapté aux lecteurs présentant un seul groupe de canvas. Si le site déchiffre les planches puis les dessine sur un canevas illisible (`toDataURL` refusé), appelez `arm_decoded_images` avant la navigation, puis `collect_decoded_images` : les octets passés à `createImageBitmap` sont lus directement. La capture du canevas reste le recours si aucun fichier n’est intercepté.
- Pour un autre format de lecteur, `bunko.download.pages.save_pages(folder, pages, read_page, progress=progress)` appelle `read_page(page)` pour obtenir les octets de chaque planche manquante. Les trois parcours partagent la numérotation, la validation des fichiers existants, l’écriture atomique et les événements de progression.
