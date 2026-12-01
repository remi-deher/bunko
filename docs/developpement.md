# Développement

Installer, tester, vérifier le style et publier.

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-browser.txt -r requirements-dev.txt -e .
```

| Tâche | Commande |
| --- | --- |
| Tests Python | `.venv/bin/python -m unittest discover -s tests` |
| Tests de l'interface (Node.js 22.7+) | `node --test tests/js/*.test.mjs` |
| Dépendances de l'interface | `cd frontend && npm ci` |
| Construction de l'interface | `cd frontend && npm run build` (résultat dans `frontend/dist/`, servi par FastAPI) |
| Interface en développement | `cd frontend && npm run dev` (rechargement à chaud, `/api` relayé vers le serveur Python du port 8000 ; `BUNKO_API` pour un autre) |
| Lint et formatage | `.venv/bin/ruff check src tests` et `.venv/bin/ruff format src tests` |
| Contrat de l'interface | `PYTHONPATH=src .venv/bin/python -m bunko.contracts.export` (après toute modification de `src/bunko/contracts/`) |
| Serveur de développement | `PYTHONPATH=src .venv/bin/python -m uvicorn bunko.api.app:app --reload` |

Les tests utilisent un dossier temporaire et un faux script de téléchargement (`tests/fakes/`) : aucun accès aux sources ni à vos fichiers. La logique pure de l'interface (`frontend/src/lib/logic.js`, `util.js`, `features/jobs/format.js`, `login/destination.js`) est testée avec le lanceur intégré de Node.js, sans navigateur ni `npm ci`. `tests/js/styles.test.mjs` vérifie que les marges et espacements viennent de l'échelle de valeurs, et que chaque composant de base est exporté par `components/ui/index.js`. Ces tests sont lancés par `python -m unittest` (`tests/test_frontend.py`, ignoré si Node.js est absent ou trop ancien). Ils ne remplacent pas un essai dans le navigateur pour les vues elles-mêmes.

Les valeurs que l'interface échange avec le serveur (énumérations métier, réglages autorisés, bornes des formulaires, options par défaut d'un téléchargement, `VOLUME_BASE`) ne sont jamais recopiées à la main : `frontend/src/lib/contracts.js` est généré depuis `src/bunko/contracts/` (`enums.py`, `limits.py`, `settings.py`) et versionné. Après une modification de ces fichiers, régénérez-le ; `tests/test_contracts.py` échoue tant qu'il n'est pas à jour. Les libellés affichés pour ces valeurs et les regroupements d'états (« à vérifier », tâche active…) sont dans `frontend/src/lib/labels.js`, dont `tests/js/contracts.test.mjs` vérifie qu'il couvre chaque valeur du contrat.

Sans `frontend/dist/`, le serveur démarre quand même : l'API répond et la page d'accueil explique comment construire l'interface. `BUNKO_WEB_DIR` permet de servir un autre dossier construit.

Style : `ruff` (lignes de 130 caractères, apostrophes ; configuration dans `pyproject.toml`). Les dépendances sont dans `requirements*.txt`, que `pyproject.toml` relit.

La CI (GitHub Actions) vérifie les workflows, le lint, les tests, la construction de l'interface et le démarrage des deux variantes de l'image. L'image Docker construit l'interface dans une première étape Node.js ; l'image finale ne contient que `frontend/dist/`. Une release se publie en poussant un tag : `git tag v1.2.3 && git push origin v1.2.3` construit et publie les images sur `ghcr.io/remi-deher/bunko` et, si Docker Hub est configuré, sur `docker.io/<DOCKERHUB_USERNAME>/bunko` (mêmes étiquettes : `1.2.3`, `1.2`, `latest`, et leurs variantes `-slim`).

Configuration de Docker Hub (une fois, dans *Settings › Secrets and variables › Actions* du dépôt GitHub) :

| Nom | Type | Valeur |
| --- | --- | --- |
| `DOCKERHUB_USERNAME` | variable | nom d'utilisateur Docker Hub |
| `DOCKERHUB_TOKEN` | secret | jeton d'accès personnel Docker Hub, droits *Read & Write* (Account settings › Personal access tokens) |

Sans la variable, la publication sur Docker Hub est simplement ignorée.
