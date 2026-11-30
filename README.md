# Rayon

Bibliothèque locale pour Mangas Origines et EpsilonSoft. Choisissez une série, des chapitres, le mode de lecture, le format et le regroupement. Les tâches sont enregistrées dans SQLite et exécutées en série.

## Lancer en local

```bash
cd ~/GitHub/manga-bibliotheque
PYTHONPATH=src ~/.local/share/mangas-origines/venv/bin/python -m uvicorn rayon.api.app:app --host 127.0.0.1 --port 8000
```

Variante, avec une installation éditable (le paquet `rayon` et la commande `rayon`, depuis le dossier du projet) :

```bash
~/.local/share/mangas-origines/venv/bin/pip install -e .
~/.local/share/mangas-origines/venv/bin/rayon --port 8000
```

Ouvrez http://127.0.0.1:8000. La base est dans `data/`. Les fichiers restent dans les dossiers habituels (`~/Mangas`, `~/Overgeared` et `~/Overgeared-livres`). EpsilonSoft utilise Chrome, Botasaurus et Weston hors écran.

## Parcours

Découvrir (recherche sur les deux sources, avec l'état de chaque source) → fiche série (couverture, chapitres, filtre, plage « 1-20 », « Nouveaux chapitres », résumé des choix) → Téléchargements (progression, Annuler / Reprendre / Réessayer, détails techniques) → Livres créés (sur la fiche et dans la bibliothèque).

L'état d'un chapitre n'est « Téléchargé » que si le suivi du script le confirme **et** que le fichier existe ; un fichier seul est signalé « À vérifier ». Deux colonnes sont ajoutées automatiquement à SQLite au premier lancement (`series.cover`, `jobs.progress`), sans toucher aux données existantes.

## Recherche

Chaque source est interrogée séparément (`GET /api/search/mangas-origines` et `/api/search/epsilonsoft`) et l'interface affiche chaque colonne dès qu'elle est prête. Mangas Origines passe par une simple requête HTTP (< 1 s). EpsilonSoft impose un navigateur (Cloudflare refuse les requêtes directes) : un processus `python -m rayon.browser.worker serve` garde ce navigateur ouvert, ce qui évite de repasser la vérification à chaque recherche (~11 s avant, ~1 s ensuite). Il est préchauffé en arrière-plan dès l'ouverture de « Découvrir » (`POST /api/search/warmup`) et se ferme seul après 10 minutes d'inactivité (`RAYON_SEARCH_IDLE`, en secondes). Les résultats sont gardés 5 minutes en mémoire ; relancer la même requête les rafraîchit. Le premier passage Cloudflare reste imposé par le site et varie (de ~8 s à près d'une minute).

## Séries présentes sur deux sources (groupes)

Une même série peut exister sur Mangas Origines et sur EpsilonSoft. Un **groupe** relie ces fiches (une par source, deux ou davantage) sans rien fusionner : chaque fiche garde son URL, ses chapitres, ses fichiers et ses tâches, et dissocier ne supprime rien.

- **Rassembler** : depuis la bibliothèque (« Même série sur EpsilonSoft ? Rassembler », proposé seulement quand les titres sont strictement identiques et sans ambiguïté) ou depuis une fiche (« Rassembler avec une fiche… », y compris pour des titres différents). Toujours confirmé par vous, jamais automatique. « Dissocier » est sur la fiche unifiée.
- **Fiche unifiée** (`#/groupe/<id>`, `GET /api/group/detail`) : chapitres = union des deux listes, pastilles `MO`/`EPS` de disponibilité, un chapitre est « téléchargé » s'il l'est sur l'une des sources, progression de lecture et chapitres lus agrégés, livres des deux sources. Le lecteur et les téléchargements utilisent la fiche qui détient réellement le fichier.
- **Téléchargement réparti** (`POST /api/jobs` avec `group`) : chaque chapitre est pris sur la **source préférée** ; s'il y manque, sur l'autre (repli, signalé dans le résumé). Un chapitre déjà téléchargé est ignoré, sauf si vous cochez « Refaire… » : il est alors pris sur une source qui ne l'a pas encore. Un chapitre déjà dans une tâche active est toujours ignoré. Un job est créé par source (même `batch`, affiché lié dans Téléchargements) : « un seul livre » ou « plusieurs livres » donnent donc un livre **par source**.
- **Actualiser** met à jour chaque source l'une après l'autre ; si l'une échoue (vérification Cloudflare), l'autre est quand même actualisée et la liste de la première est conservée.
- La recherche renvoie directement vers la fiche unifiée pour une série déjà groupée.

Tables : `series_groups(id, title, preferred, created)`, colonnes `series.group_id` et `jobs.batch` (ajoutées automatiquement, sans toucher aux données existantes).

## Couvertures et visionneuse

Les couvertures sont copiées dans `data/covers/` lors du chargement ou de l'actualisation d'une série (repli sur l'adresse distante si la copie échoue). La visionneuse lit les livres CBZ (défilement ou page par page, sens manga détecté, signets de chapitres), les PDF (lecteur du navigateur) et les images enregistrées. L'**aperçu** d'un chapitre non téléchargé est disponible pour Mangas Origines uniquement ; pour EpsilonSoft, seul le lien vers la source est proposé. Les adresses de chapitres sont enregistrées à l'actualisation : actualisez une série ancienne pour obtenir les liens.

## Architecture

```
src/rayon/
├─ config.py  db.py  models.py  naming.py  errors.py  processes.py
├─ api/        routeurs FastAPI minces (series, search, jobs, groups, reader, state) ; app.py assemble l'application
├─ services/   logique métier sans FastAPI (library, refresh, jobs, groups, reader, search, state, covers, lookup)
├─ download/   moteur de téléchargement (python -m rayon.download), livres CBZ/PDF, suivi, progression
├─ browser/    session Botasaurus, worker de recherche (sous-processus) et son client
└─ sources/    un module par site (Mangas Origines, EpsilonSoft)
web/
├─ index.html  css/style.css
└─ js/         modules ES sans étape de build (main.js est le point d'entrée)
   ├─ util.js api.js store.js state.js shell.js components.js   outils, appels API, état persistant et partagé
   ├─ router.js                                                  routage par ancre (#/decouvrir, #/serie/…, #/groupe/…)
   └─ search.js library.js series.js chapters.js download.js refresh.js groups.js books.js jobs.js reader.js   une vue par fichier
```

Côté interface, l'état d'exécution partagé est l'objet `app` de `state.js` (fiche affichée, bibliothèque, sources) ; l'état persistant (progression, chapitres lus, réglages) est `S` dans `store.js`.

Dépendances à sens unique : `api → services → db / sources / download`. Tout le SQL est dans `db.py` : des fonctions qui prennent la connexion (`db.get_series(c, url)`, `db.insert_job(c, …)`) ; le service ouvre la transaction (`with connect() as c:`) et enchaîne les appels. La progression d'un téléchargement n'est plus lue dans le texte de sortie : le moteur appelle un rappel `progress(event='chapter'|'image', …)` et, avec `--progress-json`, l'écrit en lignes `PROGRESS:{json}` que l'application relit. Les services lèvent `AppError(status, message)` ; l'API la convertit en réponse HTTP. `python -m rayon` lance le serveur (`--host`, `--port`).

## Style du code

Python : `ruff format` et `ruff check` (configuration dans `pyproject.toml` : lignes de 130 caractères, apostrophes). Les dépendances sont déclarées dans `requirements.txt`, que `pyproject.toml` relit.

```bash
uvx ruff format src tests
uvx ruff check src tests
```

## Tests du frontend

La logique pure de l'interface (`web/js/logic.js` : plages « 1-20 », résumé des chapitres, répartition entre sources) et des outils (`util.js`) est testée avec le lanceur intégré de Node.js, sans navigateur ni dépendance :

```bash
node --test tests/js
```

`tests/js/modules.test.mjs` vérifie aussi la cohérence des modules ES : imports résolus, aucun nom utilisé sans import, aucune variable globale oubliée hors de `app`. Ces tests sont lancés par `python -m unittest` (`tests/test_frontend.py`, ignoré si Node.js 22.7 ou plus récent est absent). Ils ne remplacent pas un essai dans le navigateur pour les vues elles-mêmes.

## Tests

```bash
~/.local/share/mangas-origines/venv/bin/python -m unittest discover -s tests
```

Les doublures des scripts sont dans `tests/fakes/`. Les tests utilisent un dossier temporaire et un faux script de téléchargement : aucun accès aux sources ni à vos fichiers.

## Conteneur

```bash
cd ~/GitHub/manga-bibliotheque
./scripts/start.sh
```

Le service est limité à la machine locale ; la base et les livres sont conservés dans les dossiers montés. Le premier démarrage peut créer les dossiers montés manquants. La configuration suppose un utilisateur Linux d'identifiant 1000 ; adaptez `user:` si nécessaire. Les données du profil navigateur et Cloudflare dans le conteneur sont distinctes de celles de votre navigateur. Lors des essais, EpsilonSoft a refusé de charger ses résultats dans le conteneur, même avec Chrome et un affichage virtuel. Utilisez le lancement local pour accéder aux deux sources. Mangas Origines a répondu dans le conteneur.

Arrêtez le serveur local avant de lancer le conteneur : ils utilisent tous les deux le port 8000. Pour arrêter le conteneur : `docker stop rayon` (les dossiers et la base sont conservés). La liste initiale des séries est importée du suivi existant au premier lancement local ; une série importée doit être ouverte pour charger ses chapitres. Une tâche interrompue peut être relancée : les images déjà enregistrées sont reprises.

## Composants réutilisables

- `src/rayon/browser/session.py` gère la création et la fermeture d’un navigateur Botasaurus sur un affichage Weston hors écran. Une source peut utiliser `with BrowserSession() as navigateur:` et appeler ses méthodes `navigate`, `evaluate`, `set_viewport`, `closed_canvas_groups` et `capture_stable_canvas`, sans dépendre directement de Botasaurus ou de CDP. L’affichage virtuel et son dossier temporaire sont fermés à la fermeture ; les cookies du navigateur personnel ne sont pas utilisés.
- `src/rayon/sources/epsilonsoft/session.py` contient les règles propres à EpsilonSoft : navigation, liste des chapitres et capture du lecteur. `EpsilonSession` utilise une instance de `BrowserSession` par composition ; les règles et sélecteurs du site restent dans son adaptateur.
- `src/rayon/download/images.py` regroupe la reconnaissance et la validation d’images ainsi que l’écriture atomique des fichiers. 
- `src/rayon/download/` (ex `overgeared.py`) est découpé en `cli.py` (ligne de commande), `engine.py` (orchestration), `chapters.py`, `books.py` (CBZ/PDF), `selection.py`, `tracking.py`, `http.py`, `images.py` et `progress.py` ; `src/rayon/browser/worker.py` (ex `lookup.py`) gère la recherche et `src/rayon/api/` + `src/rayon/services/` l’API et les tâches (voir « Architecture »). Ajouter un site demande encore d’adapter ces points d’entrée : la prise en charge d’une nouvelle source n’est pas automatique.

Lancer les tests :

```bash
~/.local/share/mangas-origines/venv/bin/python -m unittest discover -s tests -v
```

## Ajouter une source (site)

Chaque site est un module de `src/rayon/sources/` qui hérite de `sources.base.Source` et s'enregistre avec `register(MaSource())` ; il est chargé automatiquement. Il décrit son identité (`id`, `name`, `short`, `hosts`, `slug_prefix`, `url_hint`), ses capacités (`needs_browser`, `failure_cooldown`, `can_preview`) et implémente `parse_url`, `search`, `discover` (plus, selon le cas, `chapter_image_urls` pour un site HTTP, ou `download_chapter` pour un site à navigateur). Voir `src/rayon/sources/mangas_origines.py` (HTTP) et `src/rayon/sources/epsilonsoft/` (navigateur). Le moteur (tâches, livres, groupes, lecteur) n'a plus de test sur le nom du site.

Groupes à plusieurs sources : `POST /api/groups` accepte 2 fiches ou plus (une par source) ; `POST /api/groups/{id}/members` en ajoute une, `DELETE /api/groups/{id}/members?url=…` en retire une (à deux fiches, on dissocie le groupe). Depuis la fiche unifiée : « Ajouter une fiche… » et « retirer » à côté de chaque source.
