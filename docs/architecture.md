# Architecture

Organisation du code et dépendances entre les couches.

```
src/bunko/
├─ config.py  db.py   naming.py  errors.py  processes.py  cache.py  http.py  events.py
├─ contracts/  StrEnum métier et contrats Pydantic d'entrée/sortie + événements SSE (exposés dans /openapi.json)
├─ api/        routeurs FastAPI minces (events, series, search, follow, jobs, groups, reader, state) ; app.py assemble l'application
├─ services/   logique métier sans FastAPI (library, libraries, refresh, follow, jobs, groups, reader, search, state, covers, lookup)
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
- `src/bunko/download/` est découpé en `cli.py` (ligne de commande), `engine.py` (orchestration), `chapters.py`, `books.py` (CBZ/PDF), `selection.py`, `tracking.py`, `images.py` et `progress.py` ; `src/bunko/browser/worker.py` gère la recherche et `src/bunko/api/` + `src/bunko/services/` l’API et les tâches (voir ci-dessus et [Ajouter une source](sources.md)).
