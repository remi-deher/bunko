# Architecture

Organisation du code et dépendances entre les couches.

```
src/bunko/
├─ config.py  db.py   naming.py  errors.py  processes.py  cache.py  http.py  events.py
├─ contracts/  StrEnum métier, bornes partagées (limits.py), registre des réglages (settings.py : défaut, valeurs permises, conversion ; lu et écrit par services/settings.py), contrats Pydantic d'entrée/sortie + événements SSE (exposés dans /openapi.json) ; export.py génère frontend/src/lib/contracts.js
├─ api/        routeurs FastAPI minces (events, series, search, follow, jobs, groups, reader, state) ; app.py assemble l'application
├─ services/   logique métier sans FastAPI (library, libraries, refresh, follow, jobs, groups, reader, search, state, covers, lookup)
├─ download/   moteur de téléchargement (python -m bunko.download), livres CBZ/PDF, suivi, progression
├─ browser/    session Botasaurus, worker persistant d'une source (sous-processus), son client, ses commandes (commands.py) et le registre des navigateurs (pool.py)
└─ sources/    contrat découplé (base.py, contracts.py) et un module par site (Mangas Origines, EpsilonSoft, MangaDex, Sushi-Scan)
frontend/      interface Preact construite par Vite (sources dans src/, résultat dans dist/, servi par FastAPI)
├─ index.html  login.html  setup.html   points d'entrée (application, connexion, assistant de premier lancement)
└─ src/
   ├─ main.jsx  App.jsx            démarrage et choix de la page selon l'ancre
   ├─ styles/                      échelle de valeurs (tokens.css) et réglages globaux (base.css)
   ├─ components/ui/               composants de base réutilisables (Button, Panel, MediaCard, Dialog…)
   ├─ components/layout/           coquille, barre latérale, page et section
   ├─ lib/                         API, logique pure, contrat généré (contracts.js) et libellés (labels.js), état persistant, bus d'événements, flux SSE
   ├─ state/                       état partagé en signaux (sources, bibliothèque, routeur, thème, session)
   ├─ features/                    une fonctionnalité par dossier : discover, library, series, jobs, reader, settings
   ├─ login/                       page de connexion
   └─ setup/                       assistant de premier lancement
```

Côté interface, l'état partagé est fait de signaux (`@preact/signals`) : `state/app.js` (sources, séries, bibliothèques), `state/router.js` (page affichée), `features/series/store.js` (fiche ouverte, sélection), `features/jobs/jobs.js` (file de téléchargements), `features/jobs/history.js` (historique par série, `GET /api/jobs/history` et `/api/jobs/history/series`). L'état persistant (progression, chapitres lus, réglages) est `S` dans `lib/store.js`. Les composants et l'échelle de valeurs sont décrits dans [Interface](interface.md).

Dépendances à sens unique : `api → services → db / sources / download`. Tout le SQL est dans `db.py` : des fonctions qui prennent la connexion (`db.get_series(c, url)`, `db.insert_job(c, …)`) ; le service ouvre la transaction (`with connect() as c:`) et enchaîne les appels. La progression d'un téléchargement n'est plus lue dans le texte de sortie : le moteur appelle un rappel `progress(event='chapter'|'image', …)` et, avec `--progress-json`, l'écrit en lignes `PROGRESS:{json}` que l'application relit. Les services lèvent des exceptions métier typées (`NotFoundError`, `ConflictError`, `InvalidInputError`, etc., dans `errors.py`) ; `api/app.py` les traduit en codes HTTP. `python -m bunko` lance le serveur (`--host`, `--port`).


## Composants réutilisables


- `src/bunko/browser/session.py` gère la création et la fermeture d’un navigateur Botasaurus sur un affichage Weston hors écran. Une source peut utiliser `with BrowserSession() as navigateur:` et appeler ses méthodes `navigate`, `evaluate`, `set_viewport`, `arm_decoded_images`, `collect_decoded_images`, `closed_canvas_groups` et `capture_stable_canvas`, sans dépendre directement de Botasaurus ou de CDP. L’affichage virtuel et son dossier temporaire sont fermés à la fermeture ; les cookies du navigateur personnel ne sont pas utilisés.
- `src/bunko/sources/epsilonsoft/session.py` contient les règles propres à EpsilonSoft : navigation, liste des chapitres et capture du lecteur. `EpsilonSession` utilise une instance de `BrowserSession` par composition ; les règles et sélecteurs du site restent dans son adaptateur.
- `src/bunko/media.py` donne les formats d’image reconnus (extension, type MIME, signature des octets) ; `src/bunko/download/images.py` la validation d’une image et l’écriture atomique des fichiers. `services/covers.py` gère les couvertures enregistrées (`local:<nom>` : `is_local`, `public_url`).
- `src/bunko/waiting.py` : `poll_until` (condition interrogée jusqu’à un délai, interruptible) et `pause` remplacent les boucles d’attente du navigateur et des sources ; les machines à états (vérification Cloudflare, capture du canevas) gardent leur propre boucle.
- `src/bunko/browser/pool.py` tient un navigateur persistant par source qui en a besoin (`needs_browser`) : recherche, liste des chapitres, aperçu capturé, images (`search`, `capture`, `fetch_image`), libération du profil avant un téléchargement (`release_profile`) et arrêt (`stop_all`). Les services passent par ces fonctions ; les commandes échangées avec le worker sont l'énumération `browser.commands.WorkerCommand`.
- `src/bunko/services/libraries.py` donne les dossiers d'une série avec `series_paths(url)` → `SeriesPaths(root, images, books)` : racine de sa bibliothèque, puis dossiers que sa source y place. Lecture, téléchargement, suppression et changement de bibliothèque l'utilisent tous.
- `src/bunko/download/` est découpé en `cli.py` (ligne de commande), `options.py` (`DownloadOptions` : format, lecture, regroupement, pause, remplacement ; `to_argv` construit la commande que `services.jobs` lance, `from_cli` la relit), `engine.py` (orchestration), `chapters.py`, `books.py` (CBZ/PDF), `selection.py`, `tracking.py`, `images.py` et `progress.py` ; `src/bunko/browser/worker.py` gère la recherche et `src/bunko/api/` + `src/bunko/services/` l’API et les tâches (voir ci-dessus et [Ajouter une source](sources.md)).
