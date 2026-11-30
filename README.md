# Bunko

[![CI](https://github.com/remi-deher/bunko/actions/workflows/ci.yml/badge.svg)](https://github.com/remi-deher/bunko/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/remi-deher/bunko?include_prereleases)](https://github.com/remi-deher/bunko/releases)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)

Bibliothèque de mangas auto-hébergée : cherchez une série, choisissez vos chapitres, téléchargez-les en CBZ ou PDF, puis lisez-les dans le navigateur. Bunko suit aussi vos séries et vous prévient (ou télécharge pour vous) quand de nouveaux chapitres paraissent.

Sources prises en charge : **Mangas Origines** et **EpsilonSoft**. D'autres sites s'ajoutent sous forme de modules (voir « Ajouter une source »).

> **Usage et droits.** Bunko est un outil personnel. Vous êtes responsable du respect des conditions d'utilisation des sites interrogés et des droits d'auteur des œuvres que vous téléchargez. N'exposez pas votre instance publiquement.

## Fonctionnalités

- Recherche sur plusieurs sources, fiche série avec couverture, filtre et sélection de chapitres (« 1-20 », nouveaux chapitres).
- Téléchargement en CBZ et/ou PDF, un livre par chapitre, par lots ou un seul livre ; file de tâches avec progression, annulation et reprise.
- Visionneuse intégrée (défilement ou page par page, sens manga), signets et progression de lecture.
- Séries présentes sur plusieurs sources réunies en un **groupe** (fiche unifiée, téléchargement réparti).
- **Suivi automatique** des nouveaux chapitres, avec téléchargement automatique facultatif.
- Interface web protégée par mot de passe, données en SQLite, aucune étape de build côté interface.

## Démarrage rapide (Docker)

Prérequis : Docker avec le plugin Compose.

```yaml
# compose.yaml
services:
  bunko:
    image: ghcr.io/remi-deher/bunko:latest   # ou :slim (sans navigateur), ou un tag de version fixe
    init: true
    restart: unless-stopped
    shm_size: 1gb                             # nécessaire à Chromium (EpsilonSoft)
    ports:
      - "127.0.0.1:8000:8000"
    environment:
      PUID: "1000"                            # votre uid (`id -u`) : propriétaire des fichiers écrits
      PGID: "1000"                            # votre gid (`id -g`)
      # BUNKO_PASSWORD: "choisissez-un-mot-de-passe"   # sinon généré, affiché dans les journaux
    volumes:
      - ./data:/data                          # base SQLite, couvertures
      - ./library:/library                    # images et livres téléchargés
```

```bash
docker compose up -d
docker compose logs bunko    # mot de passe généré au premier démarrage, s'il n'est pas défini
```

Ouvrez http://127.0.0.1:8000. Pour y accéder depuis le réseau local, remplacez `127.0.0.1:8000:8000` par `8000:8000` et placez Bunko derrière un proxy HTTPS (voir « Authentification »).

Pour construire l'image vous-même : clonez le dépôt puis `./scripts/start.sh` (ou `docker compose up -d --build`) ; les réglages se font dans `.env` (modèle : `.env.example`).

## Installation depuis les sources

Prérequis : Python 3.12 ou plus récent. Pour EpsilonSoft, il faut en plus Chromium (ou Chrome) et Weston, utilisés hors écran ; sans eux, seul Mangas Origines fonctionne.

```bash
git clone https://github.com/remi-deher/bunko.git
cd bunko
python -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-browser.txt -e .
.venv/bin/bunko --host 127.0.0.1 --port 8000
```

`requirements-browser.txt` (Botasaurus) n'est utile que pour EpsilonSoft. Si Botasaurus est installé dans un autre environnement, indiquez-le avec `MANGA_BOTA_VENV`.

Ouvrez http://127.0.0.1:8000. La base est dans `data/` et les téléchargements dans `~/Mangas` par défaut (`MANGA_LIBRARY_DIR` pour changer). L'authentification est active aussi en local : le mot de passe généré est écrit dans `data/.password` (ou fixez `BUNKO_PASSWORD`, ou `BUNKO_AUTH=off` sur un réseau de confiance).

## Utilisation

### Parcours

Découvrir (recherche sur les deux sources, avec l'état de chaque source) → fiche série (couverture, chapitres, filtre, plage « 1-20 », « Nouveaux chapitres », résumé des choix) → Téléchargements (progression, Annuler / Reprendre / Réessayer, détails techniques) → Livres créés (sur la fiche et dans la bibliothèque).

L'état d'un chapitre n'est « Téléchargé » que si le suivi du script le confirme **et** que le fichier existe ; un fichier seul est signalé « À vérifier ». Deux colonnes sont ajoutées automatiquement à SQLite au premier lancement (`series.cover`, `jobs.progress`), sans toucher aux données existantes.


### Recherche

Chaque source est interrogée séparément (`GET /api/search/mangas-origines` et `/api/search/epsilonsoft`) et l'interface affiche chaque colonne dès qu'elle est prête. Mangas Origines passe par une simple requête HTTP (< 1 s). EpsilonSoft impose un navigateur (Cloudflare refuse les requêtes directes) : un processus `python -m bunko.browser.worker serve` garde ce navigateur ouvert, ce qui évite de repasser la vérification à chaque recherche (~11 s avant, ~1 s ensuite). Il est préchauffé en arrière-plan dès l'ouverture de « Découvrir » (`POST /api/search/warmup`) et se ferme seul après 10 minutes d'inactivité (`BUNKO_SEARCH_IDLE`, en secondes). Les résultats sont gardés 5 minutes en mémoire ; relancer la même requête les rafraîchit. Le premier passage Cloudflare reste imposé par le site et varie (de ~8 s à près d'une minute).


### Séries présentes sur deux sources (groupes)

Une même série peut exister sur Mangas Origines et sur EpsilonSoft. Un **groupe** relie ces fiches (une par source, deux ou davantage) sans rien fusionner : chaque fiche garde son URL, ses chapitres, ses fichiers et ses tâches, et dissocier ne supprime rien.

- **Rassembler** : depuis la bibliothèque (« Même série sur EpsilonSoft ? Rassembler », proposé seulement quand les titres sont strictement identiques et sans ambiguïté) ou depuis une fiche (« Rassembler avec une fiche… », y compris pour des titres différents). Toujours confirmé par vous, jamais automatique. « Dissocier » est sur la fiche unifiée.
- **Fiche unifiée** (`#/groupe/<id>`, `GET /api/group/detail`) : chapitres = union des deux listes, pastilles `MO`/`EPS` de disponibilité, un chapitre est « téléchargé » s'il l'est sur l'une des sources, progression de lecture et chapitres lus agrégés, livres des deux sources. Le lecteur et les téléchargements utilisent la fiche qui détient réellement le fichier.
- **Téléchargement réparti** (`POST /api/jobs` avec `group`) : chaque chapitre est pris sur la **source préférée** ; s'il y manque, sur l'autre (repli, signalé dans le résumé). Un chapitre déjà téléchargé est ignoré, sauf si vous cochez « Refaire… » : il est alors pris sur une source qui ne l'a pas encore. Un chapitre déjà dans une tâche active est toujours ignoré. Un job est créé par source (même `batch`, affiché lié dans Téléchargements) : « un seul livre » ou « plusieurs livres » donnent donc un livre **par source**.
- **Actualiser** met à jour chaque source l'une après l'autre ; si l'une échoue (vérification Cloudflare), l'autre est quand même actualisée et la liste de la première est conservée.
- La recherche renvoie directement vers la fiche unifiée pour une série déjà groupée.

Tables : `series_groups(id, title, preferred, created)`, colonnes `series.group_id` et `jobs.batch` (ajoutées automatiquement, sans toucher aux données existantes).


### Suivi automatique des nouveaux chapitres

Une série peut être **suivie** : Bunko l'actualise périodiquement et signale les chapitres ajoutés, sans que vous ouvriez sa fiche.

- **Suivre** : bouton « 🔔 Suivre » sur la fiche (sur une fiche unifiée, il s'applique à toutes les sources du groupe). La bibliothèque affiche une pastille « 🔔 Suivie », un filtre « Suivies » et le badge « +N » habituel pour les chapitres nouveaux.
- **Réglages** : panneau « Suivi automatique » de la bibliothèque : activation, fréquence (de toutes les heures à toutes les semaines, 6 h par défaut) pause nocturne (par exemple de 23 h à 7 h) et limite du téléchargement automatique. Ils sont enregistrés dans la table `settings` (`follow_enabled`, `follow_interval` en heures entre 1 et 168, `follow_quiet` au format `23-7`, `follow_max_chapters` entre 1 et 200, 20 par défaut).
- **Vérifier maintenant** rend toutes les séries suivies dues tout de suite, en ignorant l'intervalle et la pause nocturne ; elles sont quand même vérifiées une à la fois.
- **Fonctionnement** : un thread démarre avec le serveur (`services/follow.py`). Il laisse 30 s au démarrage, examine la liste toutes les minutes et vérifie au plus une série due, la moins récemment vérifiée d'abord, avec 2 minutes d'écart entre deux séries (le navigateur hors écran est lourd). Il passe par l'actualisation habituelle : une seule à la fois, et le délai d'attente après échecs de `refresh` s'applique. Il ne tourne que tant que le serveur tourne ; `last_check` est en base, donc un redémarrage ne revérifie pas tout.
- **Échecs** (typiquement la vérification Cloudflare d'EpsilonSoft) : réessai après 5 min, puis 10 min (plafonné à l'intervalle), puis abandon au 3ᵉ échec de suite jusqu'au prochain cycle. Une actualisation manuelle en cours ou un délai d'attente ne comptent pas comme des échecs : la vérification est simplement reportée d'une minute. **Alerte** : quand deux cycles de suite sont abandonnés (6 tentatives), la série est signalée dans le panneau (liste « ⚠ en échec », avec la dernière erreur), par l'événement `follow.note` et par `alert` dans `GET /api/follow` ; elle disparaît à la première vérification réussie, ou si on ne suit plus la série. Les compteurs sont en mémoire : un redémarrage du serveur les remet à zéro.
- **Nouveaux chapitres** : `save_series` renvoie les chapitres ajoutés (rien à la première découverte d'une série) et publie l'événement SSE `series.new_chapters` ; l'interface met à jour la bibliothèque et envoie une notification du navigateur si la fenêtre est cachée et que vous l'avez autorisée (bouton de la page Téléchargements).
- **Téléchargement automatique** (case de la fiche, après confirmation) : à chaque actualisation réussie, y compris manuelle, les chapitres ajoutés d'une série suivie sont téléchargés avec ses réglages (sinon vos derniers choix, sinon CBZ / webtoon / un livre par chapitre). Les chapitres déjà présents au moment de l'activation ne le sont pas. **Plafond réglable : 20 chapitres par actualisation par défaut** (panneau, 1 à 200) ; au-delà (liste republiée, erreur de la source), rien n'est téléchargé et une note l'indique. Une série d'un groupe passe par le groupe : un chapitre déjà pris ou en cours sur l'autre source est ignoré. L'issue de chaque tentative est dans `note` (`GET /api/follow`) et l'événement `follow.note`.

API : `PUT /api/series/follow` (`{url, follow, auto_download}`), `GET /api/follow` (réglages, prochaine vérification, séries suivies avec `last_check`, `last_new`, `failures`, `note`, `alert`), `PUT /api/follow/settings` (`enabled`, `interval_hours`, `quiet`, `max_chapters`, mise à jour partielle ; `quiet` vide coupe la pause), `POST /api/follow/run`. Colonnes ajoutées automatiquement à `series` : `follow`, `auto_download`, `last_check`, `last_new`.


### Couvertures et visionneuse

Les couvertures sont copiées dans `data/covers/` lors du chargement ou de l'actualisation d'une série (repli sur l'adresse distante si la copie échoue). La visionneuse lit les livres CBZ (défilement ou page par page, sens manga détecté, signets de chapitres), les PDF (lecteur du navigateur) et les images enregistrées. L'**aperçu** d'un chapitre non téléchargé est disponible pour Mangas Origines uniquement ; pour EpsilonSoft, seul le lien vers la source est proposé. Les adresses de chapitres sont enregistrées à l'actualisation : actualisez une série ancienne pour obtenir les liens.

## Configuration

Variables d'environnement (dans l'image Docker, ou en ligne de commande pour une installation depuis les sources).

| Variable | Rôle | Défaut |
| --- | --- | --- |
| `PUID`, `PGID` | image Docker : utilisateur propriétaire des fichiers écrits (le conteneur démarre en root puis abandonne ses droits) | `568` |
| `BUNKO_CHOWN_LIBRARY=1` | image Docker : applique `PUID:PGID` à `/library` au démarrage (récursif) ; sinon seuls `/data` et le profil sont modifiés, et le démarrage échoue avec un message clair si `/library` n'est pas inscriptible | `0` |
| `BUNKO_PASSWORD` / `BUNKO_PASSWORD_FILE` | mot de passe de l'interface (8 caractères minimum) | généré, conservé dans `data/.password` (`/data/.password` en Docker) et affiché une fois dans les journaux |
| `BUNKO_AUTH=off` | désactive l'authentification (réseau de confiance uniquement) | actif |
| `BUNKO_COOKIE_SECURE` | `1` derrière HTTPS, `0` sinon | `auto` (suit `X-Forwarded-Proto`) |
| `BUNKO_SESSION_DAYS` | durée d'une session | `30` |
| `FORWARDED_ALLOW_IPS` | proxys de confiance pour `X-Forwarded-For` (limitation des essais par adresse) | `127.0.0.1` |
| `BUNKO_SEARCH_IDLE` | secondes d'inactivité avant fermeture du navigateur de recherche | `600` |
| `MANGA_DATA` / `MANGA_LIBRARY_DIR` | dossiers de données et de bibliothèque | `./data` et `~/Mangas` (`/data` et `/library` en Docker) |
| `MANGA_IMAGES_DIR_<SLUG>` / `MANGA_BOOKS_DIR_<SLUG>` | dossier particulier pour une série Mangas Origines ; `<SLUG>` est le nom de la série en majuscules, tirets remplacés par des soulignés (ex. `MANGA_IMAGES_DIR_MA_SERIE`) | `<bibliothèque>/<slug>/{images,livres}` |
| `BUNKO_CHROME`, `BUNKO_CHROME_ARGS` | chemin du navigateur et arguments supplémentaires | détection automatique |
| `BUNKO_SOFTWARE_GL=1` | émule WebGL par logiciel (SwiftShader), nécessaire sans GPU : EpsilonSoft refuse de charger ses résultats sans cela | activé dans l'image Docker |
| `MANGA_BOTA_VENV` | environnement Python contenant Botasaurus, s'il est séparé | aucun |

Le conteneur démarré avec `user:` ou `--user` n'est pas root : `PUID`/`PGID` sont alors ignorés et les dossiers montés doivent déjà lui appartenir.

### Variantes de l'image

| Variante | Contenu | Taille | Sources |
| --- | --- | --- | --- |
| complète (`latest`, `x.y.z`) | Chromium + Weston | ~1,8 Go | Mangas Origines et EpsilonSoft |
| `slim` (`slim`, `x.y.z-slim`) | sans navigateur | ~250 Mo | Mangas Origines seulement |

Chromium vient des paquets Debian ; l'image de base est figée par empreinte et mise à jour par Dependabot.

### Authentification

Un mot de passe unique, vérifié à `/api/auth/login`, donne un cookie de session signé (`HttpOnly`, `SameSite=Lax`, `Secure` sous HTTPS). Toute l'API et l'interface en dépendent, sauf `/healthz` et la page de connexion. Cinq échecs en cinq minutes depuis une même adresse bloquent les essais suivants (429). Changer le mot de passe ferme toutes les sessions. L'interface n'est pas faite pour être exposée telle quelle sur Internet : placez-la derrière un proxy HTTPS (et réglez `BUNKO_COOKIE_SECURE` et `FORWARDED_ALLOW_IPS`).

### Déploiement sur TrueNAS SCALE

`deploy/truenas/compose.yaml` se colle dans Apps → Custom App → Install via YAML. Adaptez `PUID`/`PGID` et les deux chemins de datasets, et choisissez un tag de version plutôt que `latest`. Mot de passe : définissez `BUNKO_PASSWORD`, ou lisez celui qui est généré dans les journaux de l'application.

### Contrôle de l'image

`scripts/smoke-test.sh <image>` démarre une image et vérifie la santé, le refus sans session, la connexion et le propriétaire de la base (exécuté par la CI sur les deux variantes).

## Développement

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-browser.txt -r requirements-dev.txt -e .
```

| Tâche | Commande |
| --- | --- |
| Tests Python | `.venv/bin/python -m unittest discover -s tests` |
| Tests de l'interface (Node.js 22.7+) | `node --test tests/js/*.test.mjs` |
| Lint et formatage | `.venv/bin/ruff check src tests` et `.venv/bin/ruff format src tests` |
| Serveur de développement | `PYTHONPATH=src .venv/bin/python -m uvicorn bunko.api.app:app --reload` |

Les tests utilisent un dossier temporaire et un faux script de téléchargement (`tests/fakes/`) : aucun accès aux sources ni à vos fichiers. La logique pure de l'interface (`web/js/logic.js`, `util.js`) est testée avec le lanceur intégré de Node.js, sans navigateur ; `tests/js/modules.test.mjs` vérifie aussi la cohérence des modules ES (imports résolus, aucune variable globale oubliée). Ces tests sont lancés par `python -m unittest` (`tests/test_frontend.py`, ignoré si Node.js est absent ou trop ancien). Ils ne remplacent pas un essai dans le navigateur pour les vues elles-mêmes.

Style : `ruff` (lignes de 130 caractères, apostrophes ; configuration dans `pyproject.toml`). Les dépendances sont dans `requirements*.txt`, que `pyproject.toml` relit.

La CI (GitHub Actions) vérifie les workflows, le lint, les tests et le démarrage des deux variantes de l'image. Une release se publie en poussant un tag : `git tag v1.2.3 && git push origin v1.2.3` construit et publie les images sur `ghcr.io/remi-deher/bunko`.

## Architecture

```
src/bunko/
├─ config.py  db.py   naming.py  errors.py  processes.py  cache.py  http.py  events.py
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

## Composants réutilisables

- `src/bunko/browser/session.py` gère la création et la fermeture d’un navigateur Botasaurus sur un affichage Weston hors écran. Une source peut utiliser `with BrowserSession() as navigateur:` et appeler ses méthodes `navigate`, `evaluate`, `set_viewport`, `closed_canvas_groups` et `capture_stable_canvas`, sans dépendre directement de Botasaurus ou de CDP. L’affichage virtuel et son dossier temporaire sont fermés à la fermeture ; les cookies du navigateur personnel ne sont pas utilisés.
- `src/bunko/sources/epsilonsoft/session.py` contient les règles propres à EpsilonSoft : navigation, liste des chapitres et capture du lecteur. `EpsilonSession` utilise une instance de `BrowserSession` par composition ; les règles et sélecteurs du site restent dans son adaptateur.
- `src/bunko/download/images.py` regroupe la reconnaissance et la validation d’images ainsi que l’écriture atomique des fichiers. 
- `src/bunko/download/` est découpé en `cli.py` (ligne de commande), `engine.py` (orchestration), `chapters.py`, `books.py` (CBZ/PDF), `selection.py`, `tracking.py`, `images.py` et `progress.py` ; `src/bunko/browser/worker.py` gère la recherche et `src/bunko/api/` + `src/bunko/services/` l’API et les tâches (voir « Architecture » et « Ajouter une source »).

## Ajouter une source (site)

Chaque site est un module de `src/bunko/sources/` qui hérite de `sources.base.Source` et s'enregistre avec `register(MaSource())` ; il est chargé automatiquement. Il décrit son identité (`id`, `name`, `short`, `hosts`, `slug_prefix`, `url_hint`), ses capacités déclaratives (`needs_browser`, `failure_cooldown`, `can_preview`) et implémente `parse_url`, `search`, `discover`, ainsi que le protocole d'acquisition adapté (`HttpImageSource` avec `chapter_image_urls` pour un site HTTP, ou `CustomChapterDownloader` avec `download_chapter` pour un site à navigateur — voir `src/bunko/sources/contracts.py`). Voir `src/bunko/sources/mangas_origines.py` (HTTP) et `src/bunko/sources/epsilonsoft/` (navigateur). Le paquet `sources` ne dépend pas de `download`, et la racine locale des mangas est configurable via `MANGA_LIBRARY_DIR`.

Groupes à plusieurs sources : `POST /api/groups` accepte 2 fiches ou plus (une par source) ; `POST /api/groups/{id}/members` en ajoute une, `DELETE /api/groups/{id}/members?url=…` en retire une (à deux fiches, on dissocie le groupe). Depuis la fiche unifiée : « Ajouter une fiche… » et « retirer » à côté de chaque source.

## Licence

[MIT](LICENSE).
