# Bunko

[![CI](https://github.com/remi-deher/bunko/actions/workflows/ci.yml/badge.svg)](https://github.com/remi-deher/bunko/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/remi-deher/bunko?include_prereleases)](https://github.com/remi-deher/bunko/releases)

Bibliothèque locale pour Mangas Origines et EpsilonSoft. Choisissez une série, des chapitres, le mode de lecture, le format et le regroupement. Les tâches sont enregistrées dans SQLite et exécutées en série.

## Lancer en local

```bash
cd ~/GitHub/manga-bibliotheque
PYTHONPATH=src .venv/bin/python -m uvicorn bunko.api.app:app --host 127.0.0.1 --port 8000
```

L'authentification est active aussi en local : le mot de passe généré se trouve dans `data/.password` (ou fixez `BUNKO_PASSWORD`, ou `BUNKO_AUTH=off`).

Variante, avec une installation éditable (le paquet `bunko` et la commande `bunko`, depuis le dossier du projet) :

```bash
.venv/bin/pip install -r requirements-browser.txt -e .
.venv/bin/bunko --port 8000
```

Ouvrez http://127.0.0.1:8000. La base est dans `data/`. Les fichiers vont dans le dossier de bibliothèque (`~/Mangas` par défaut, réglable avec `MANGA_LIBRARY_DIR`). EpsilonSoft utilise Chrome, Botasaurus et Weston hors écran.

## Parcours

Découvrir (recherche sur les deux sources, avec l'état de chaque source) → fiche série (couverture, chapitres, filtre, plage « 1-20 », « Nouveaux chapitres », résumé des choix) → Téléchargements (progression, Annuler / Reprendre / Réessayer, détails techniques) → Livres créés (sur la fiche et dans la bibliothèque).

L'état d'un chapitre n'est « Téléchargé » que si le suivi du script le confirme **et** que le fichier existe ; un fichier seul est signalé « À vérifier ». Deux colonnes sont ajoutées automatiquement à SQLite au premier lancement (`series.cover`, `jobs.progress`), sans toucher aux données existantes.

## Recherche

Chaque source est interrogée séparément (`GET /api/search/mangas-origines` et `/api/search/epsilonsoft`) et l'interface affiche chaque colonne dès qu'elle est prête. Mangas Origines passe par une simple requête HTTP (< 1 s). EpsilonSoft impose un navigateur (Cloudflare refuse les requêtes directes) : un processus `python -m bunko.browser.worker serve` garde ce navigateur ouvert, ce qui évite de repasser la vérification à chaque recherche (~11 s avant, ~1 s ensuite). Il est préchauffé en arrière-plan dès l'ouverture de « Découvrir » (`POST /api/search/warmup`) et se ferme seul après 10 minutes d'inactivité (`BUNKO_SEARCH_IDLE`, en secondes). Les résultats sont gardés 5 minutes en mémoire ; relancer la même requête les rafraîchit. Le premier passage Cloudflare reste imposé par le site et varie (de ~8 s à près d'une minute).

## Séries présentes sur deux sources (groupes)

Une même série peut exister sur Mangas Origines et sur EpsilonSoft. Un **groupe** relie ces fiches (une par source, deux ou davantage) sans rien fusionner : chaque fiche garde son URL, ses chapitres, ses fichiers et ses tâches, et dissocier ne supprime rien.

- **Rassembler** : depuis la bibliothèque (« Même série sur EpsilonSoft ? Rassembler », proposé seulement quand les titres sont strictement identiques et sans ambiguïté) ou depuis une fiche (« Rassembler avec une fiche… », y compris pour des titres différents). Toujours confirmé par vous, jamais automatique. « Dissocier » est sur la fiche unifiée.
- **Fiche unifiée** (`#/groupe/<id>`, `GET /api/group/detail`) : chapitres = union des deux listes, pastilles `MO`/`EPS` de disponibilité, un chapitre est « téléchargé » s'il l'est sur l'une des sources, progression de lecture et chapitres lus agrégés, livres des deux sources. Le lecteur et les téléchargements utilisent la fiche qui détient réellement le fichier.
- **Téléchargement réparti** (`POST /api/jobs` avec `group`) : chaque chapitre est pris sur la **source préférée** ; s'il y manque, sur l'autre (repli, signalé dans le résumé). Un chapitre déjà téléchargé est ignoré, sauf si vous cochez « Refaire… » : il est alors pris sur une source qui ne l'a pas encore. Un chapitre déjà dans une tâche active est toujours ignoré. Un job est créé par source (même `batch`, affiché lié dans Téléchargements) : « un seul livre » ou « plusieurs livres » donnent donc un livre **par source**.
- **Actualiser** met à jour chaque source l'une après l'autre ; si l'une échoue (vérification Cloudflare), l'autre est quand même actualisée et la liste de la première est conservée.
- La recherche renvoie directement vers la fiche unifiée pour une série déjà groupée.

Tables : `series_groups(id, title, preferred, created)`, colonnes `series.group_id` et `jobs.batch` (ajoutées automatiquement, sans toucher aux données existantes).

## Suivi automatique des nouveaux chapitres

Une série peut être **suivie** : Bunko l'actualise périodiquement et signale les chapitres ajoutés, sans que vous ouvriez sa fiche.

- **Suivre** : bouton « 🔔 Suivre » sur la fiche (sur une fiche unifiée, il s'applique à toutes les sources du groupe). La bibliothèque affiche une pastille « 🔔 Suivie », un filtre « Suivies » et le badge « +N » habituel pour les chapitres nouveaux.
- **Réglages** : panneau « Suivi automatique » de la bibliothèque : activation, fréquence (de toutes les heures à toutes les semaines, 6 h par défaut) pause nocturne (par exemple de 23 h à 7 h) et limite du téléchargement automatique. Ils sont enregistrés dans la table `settings` (`follow_enabled`, `follow_interval` en heures entre 1 et 168, `follow_quiet` au format `23-7`, `follow_max_chapters` entre 1 et 200, 20 par défaut).
- **Vérifier maintenant** rend toutes les séries suivies dues tout de suite, en ignorant l'intervalle et la pause nocturne ; elles sont quand même vérifiées une à la fois.
- **Fonctionnement** : un thread démarre avec le serveur (`services/follow.py`). Il laisse 30 s au démarrage, examine la liste toutes les minutes et vérifie au plus une série due, la moins récemment vérifiée d'abord, avec 2 minutes d'écart entre deux séries (le navigateur hors écran est lourd). Il passe par l'actualisation habituelle : une seule à la fois, et le délai d'attente après échecs de `refresh` s'applique. Il ne tourne que tant que le serveur tourne ; `last_check` est en base, donc un redémarrage ne revérifie pas tout.
- **Échecs** (typiquement la vérification Cloudflare d'EpsilonSoft) : réessai après 5 min, puis 10 min (plafonné à l'intervalle), puis abandon au 3ᵉ échec de suite jusqu'au prochain cycle. Une actualisation manuelle en cours ou un délai d'attente ne comptent pas comme des échecs : la vérification est simplement reportée d'une minute. **Alerte** : quand deux cycles de suite sont abandonnés (6 tentatives), la série est signalée dans le panneau (liste « ⚠ en échec », avec la dernière erreur), par l'événement `follow.note` et par `alert` dans `GET /api/follow` ; elle disparaît à la première vérification réussie, ou si on ne suit plus la série. Les compteurs sont en mémoire : un redémarrage du serveur les remet à zéro.
- **Nouveaux chapitres** : `save_series` renvoie les chapitres ajoutés (rien à la première découverte d'une série) et publie l'événement SSE `series.new_chapters` ; l'interface met à jour la bibliothèque et envoie une notification du navigateur si la fenêtre est cachée et que vous l'avez autorisée (bouton de la page Téléchargements).
- **Téléchargement automatique** (case de la fiche, après confirmation) : à chaque actualisation réussie, y compris manuelle, les chapitres ajoutés d'une série suivie sont téléchargés avec ses réglages (sinon vos derniers choix, sinon CBZ / webtoon / un livre par chapitre). Les chapitres déjà présents au moment de l'activation ne le sont pas. **Plafond réglable : 20 chapitres par actualisation par défaut** (panneau, 1 à 200) ; au-delà (liste republiée, erreur de la source), rien n'est téléchargé et une note l'indique. Une série d'un groupe passe par le groupe : un chapitre déjà pris ou en cours sur l'autre source est ignoré. L'issue de chaque tentative est dans `note` (`GET /api/follow`) et l'événement `follow.note`.

API : `PUT /api/series/follow` (`{url, follow, auto_download}`), `GET /api/follow` (réglages, prochaine vérification, séries suivies avec `last_check`, `last_new`, `failures`, `note`, `alert`), `PUT /api/follow/settings` (`enabled`, `interval_hours`, `quiet`, `max_chapters`, mise à jour partielle ; `quiet` vide coupe la pause), `POST /api/follow/run`. Colonnes ajoutées automatiquement à `series` : `follow`, `auto_download`, `last_check`, `last_new`.

## Couvertures et visionneuse

Les couvertures sont copiées dans `data/covers/` lors du chargement ou de l'actualisation d'une série (repli sur l'adresse distante si la copie échoue). La visionneuse lit les livres CBZ (défilement ou page par page, sens manga détecté, signets de chapitres), les PDF (lecteur du navigateur) et les images enregistrées. L'**aperçu** d'un chapitre non téléchargé est disponible pour Mangas Origines uniquement ; pour EpsilonSoft, seul le lien vers la source est proposé. Les adresses de chapitres sont enregistrées à l'actualisation : actualisez une série ancienne pour obtenir les liens.

## Architecture

```
src/bunko/
├─ config.py  db.py  models.py  naming.py  errors.py  processes.py  cache.py  http.py  events.py
├─ contracts/  StrEnum métier et contrats Pydantic d'entrée/sortie + événements SSE (exposés dans /openapi.json)
├─ api/        routeurs FastAPI minces (events, series, search, follow, jobs, groups, reader, state) ; app.py assemble l'application
├─ services/   logique métier sans FastAPI (library, refresh, follow, jobs, groups, reader, search, state, covers, lookup)
├─ download/   moteur de téléchargement (python -m bunko.download), livres CBZ/PDF, suivi, progression
├─ browser/    session Botasaurus, worker de recherche (sous-processus) et son client
└─ sources/    contrat découplé (base.py, contracts.py) et un module par site (Mangas Origines, EpsilonSoft)
web/
├─ index.html  css/style.css
└─ js/         modules ES sans étape de build (main.js est le point d'entrée)
   ├─ util.js api.js store.js state.js events.js shell.js components.js   outils, API, SSE, état persistant et partagé
   ├─ router.js                                                  routage par ancre (#/decouvrir, #/serie/…, #/groupe/…)
   └─ search.js library.js series.js chapters.js download.js refresh.js groups.js follow.js books.js jobs.js reader.js   une vue par fichier
```

Côté interface, l'état d'exécution partagé est l'objet `app` de `state.js` (fiche affichée, bibliothèque, sources) ; l'état persistant (progression, chapitres lus, réglages) est `S` dans `store.js`.

Dépendances à sens unique : `api → services → db / sources / download`. Tout le SQL est dans `db.py` : des fonctions qui prennent la connexion (`db.get_series(c, url)`, `db.insert_job(c, …)`) ; le service ouvre la transaction (`with connect() as c:`) et enchaîne les appels. La progression d'un téléchargement n'est plus lue dans le texte de sortie : le moteur appelle un rappel `progress(event='chapter'|'image', …)` et, avec `--progress-json`, l'écrit en lignes `PROGRESS:{json}` que l'application relit. Les services lèvent des exceptions métier typées (`NotFoundError`, `ConflictError`, `InvalidInputError`, etc., dans `errors.py`) ; `api/app.py` les traduit en codes HTTP. `python -m bunko` lance le serveur (`--host`, `--port`).

## Style du code

Python : `ruff format` et `ruff check` (configuration dans `pyproject.toml` : lignes de 130 caractères, apostrophes). Les dépendances sont déclarées dans `requirements.txt`, que `pyproject.toml` relit.

```bash
uvx ruff format src tests
uvx ruff check src tests
```

## Tests du frontend

La logique pure de l'interface (`web/js/logic.js` : plages « 1-20 », résumé des chapitres, répartition entre sources) et des outils (`util.js`) est testée avec le lanceur intégré de Node.js, sans navigateur ni dépendance :

```bash
node --test tests/js/*.test.mjs
```

`tests/js/modules.test.mjs` vérifie aussi la cohérence des modules ES : imports résolus, aucun nom utilisé sans import, aucune variable globale oubliée hors de `app`. Ces tests sont lancés par `python -m unittest` (`tests/test_frontend.py`, ignoré si Node.js 22.7 ou plus récent est absent). Ils ne remplacent pas un essai dans le navigateur pour les vues elles-mêmes.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests
```

Les doublures des scripts sont dans `tests/fakes/`. Les tests utilisent un dossier temporaire et un faux script de téléchargement : aucun accès aux sources ni à vos fichiers.

## Conteneur

### Essai local

```bash
./scripts/start.sh        # docker compose up -d --build ; crée .env avec votre uid/gid
```

L'interface est sur http://127.0.0.1:8000. Les variables (`PUID`, `PGID`, `BUNKO_PASSWORD`, dossiers…) se règlent dans `.env` (modèle : `.env.example`). Arrêt : `docker compose down` (ou `docker rm -f bunko` sans le plugin Compose) (la base et les livres restent dans `./data` et `./library`).

### Image

| Variante | Contenu | Taille | Sources |
| --- | --- | --- | --- |
| complète (`latest`, `x.y.z`) | Chromium + Weston | ~1,8 Go | Mangas Origines et EpsilonSoft |
| `slim` (`INSTALL_BROWSER=false`) | sans navigateur | ~250 Mo | Mangas Origines seulement |

Chromium vient des paquets Debian (plus de téléchargement de Chrome au build) ; l'image de base est figée par empreinte et mise à jour par Dependabot. Sans GPU, le conteneur fait émuler WebGL par SwiftShader (`BUNKO_SOFTWARE_GL=1`) : EpsilonSoft refuse de charger ses résultats sans cela. Le navigateur se règle avec `BUNKO_CHROME` (chemin) et `BUNKO_CHROME_ARGS` (arguments supplémentaires).

### Configuration (variables d'environnement)

| Variable | Rôle | Défaut |
| --- | --- | --- |
| `PUID`, `PGID` | utilisateur propriétaire des fichiers écrits (le conteneur démarre en root puis abandonne ses droits) | `568` (utilisateur `apps` de TrueNAS) |
| `BUNKO_CHOWN_LIBRARY=1` | applique `PUID:PGID` à `/library` au démarrage (récursif) ; sinon seuls `/data` et le profil sont modifiés, et le démarrage échoue avec un message clair si `/library` n'est pas inscriptible | `0` |
| `BUNKO_PASSWORD` / `BUNKO_PASSWORD_FILE` | mot de passe de l'interface (8 caractères minimum) | généré, conservé dans `/data/.password` et affiché une fois dans les journaux |
| `BUNKO_AUTH=off` | désactive l'authentification (réseau de confiance uniquement) | actif |
| `BUNKO_COOKIE_SECURE` | `1` derrière HTTPS, `0` sinon | `auto` (suit `X-Forwarded-Proto`) |
| `BUNKO_SESSION_DAYS` | durée d'une session | `30` |
| `FORWARDED_ALLOW_IPS` | proxys de confiance pour `X-Forwarded-For` (limitation des essais par adresse) | `127.0.0.1` |
| `MANGA_DATA` / `MANGA_LIBRARY_DIR` | dossiers de données et de bibliothèque | `/data` / `/library` |
| `MANGA_IMAGES_DIR_<SLUG>` / `MANGA_BOOKS_DIR_<SLUG>` | dossier particulier pour une série Mangas Origines (ex. `MANGA_IMAGES_DIR_OVERGEARED`) | disposition `<bibliothèque>/<slug>/{images,livres}` |

Le conteneur démarré avec `user:` ou `--user` n'est pas root : `PUID`/`PGID` sont alors ignorés et les dossiers montés doivent déjà lui appartenir. `shm_size: 1gb` est nécessaire à Chromium.

### Authentification

Un mot de passe unique, vérifié à `/api/auth/login`, donne un cookie de session signé (`HttpOnly`, `SameSite=Lax`, `Secure` sous HTTPS). Toute l'API et l'interface en dépendent, sauf `/healthz` et la page de connexion. Cinq échecs en cinq minutes depuis une même adresse bloquent les essais suivants (429). Changer le mot de passe ferme toutes les sessions. L'interface n'est pas faite pour être exposée telle quelle sur Internet : placez-la derrière un proxy HTTPS.

### TrueNAS (Custom App)

`deploy/truenas/compose.yaml` se colle dans Apps → Custom App → Install via YAML. Adaptez l'image, `PUID`/`PGID` et les deux chemins de datasets. Mot de passe : définissez `BUNKO_PASSWORD`, ou lisez celui qui est généré dans les journaux de l'application.

### Contrôles

`scripts/smoke-test.sh <image>` démarre une image et vérifie la santé, le refus sans session, la connexion et le propriétaire de la base (exécuté par la CI sur les deux variantes).

## Composants réutilisables

- `src/bunko/browser/session.py` gère la création et la fermeture d’un navigateur Botasaurus sur un affichage Weston hors écran. Une source peut utiliser `with BrowserSession() as navigateur:` et appeler ses méthodes `navigate`, `evaluate`, `set_viewport`, `closed_canvas_groups` et `capture_stable_canvas`, sans dépendre directement de Botasaurus ou de CDP. L’affichage virtuel et son dossier temporaire sont fermés à la fermeture ; les cookies du navigateur personnel ne sont pas utilisés.
- `src/bunko/sources/epsilonsoft/session.py` contient les règles propres à EpsilonSoft : navigation, liste des chapitres et capture du lecteur. `EpsilonSession` utilise une instance de `BrowserSession` par composition ; les règles et sélecteurs du site restent dans son adaptateur.
- `src/bunko/download/images.py` regroupe la reconnaissance et la validation d’images ainsi que l’écriture atomique des fichiers. 
- `src/bunko/download/` est découpé en `cli.py` (ligne de commande), `engine.py` (orchestration), `chapters.py`, `books.py` (CBZ/PDF), `selection.py`, `tracking.py`, `http.py`, `images.py` et `progress.py` ; `src/bunko/browser/worker.py` gère la recherche et `src/bunko/api/` + `src/bunko/services/` l’API et les tâches (voir « Architecture » et « Ajouter une source »).

Lancer les tests :

```bash
.venv/bin/python -m unittest discover -s tests -v
```

## Ajouter une source (site)

Chaque site est un module de `src/bunko/sources/` qui hérite de `sources.base.Source` et s'enregistre avec `register(MaSource())` ; il est chargé automatiquement. Il décrit son identité (`id`, `name`, `short`, `hosts`, `slug_prefix`, `url_hint`), ses capacités déclaratives (`needs_browser`, `failure_cooldown`, `can_preview`) et implémente `parse_url`, `search`, `discover`, ainsi que le protocole d'acquisition adapté (`HttpImageSource` avec `chapter_image_urls` pour un site HTTP, ou `CustomChapterDownloader` avec `download_chapter` pour un site à navigateur — voir `src/bunko/sources/contracts.py`). Voir `src/bunko/sources/mangas_origines.py` (HTTP) et `src/bunko/sources/epsilonsoft/` (navigateur). Le paquet `sources` ne dépend pas de `download`, et la racine locale des mangas est configurable via `MANGA_LIBRARY_DIR`.

Groupes à plusieurs sources : `POST /api/groups` accepte 2 fiches ou plus (une par source) ; `POST /api/groups/{id}/members` en ajoute une, `DELETE /api/groups/{id}/members?url=…` en retire une (à deux fiches, on dissocie le groupe). Depuis la fiche unifiée : « Ajouter une fiche… » et « retirer » à côté de chaque source.

## Licence

[MIT](LICENSE).
