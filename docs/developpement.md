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
| Lint et formatage | `.venv/bin/ruff check src tests` et `.venv/bin/ruff format src tests` |
| Serveur de développement | `PYTHONPATH=src .venv/bin/python -m uvicorn bunko.api.app:app --reload` |

Les tests utilisent un dossier temporaire et un faux script de téléchargement (`tests/fakes/`) : aucun accès aux sources ni à vos fichiers. La logique pure de l'interface (`web/js/logic.js`, `util.js`) est testée avec le lanceur intégré de Node.js, sans navigateur ; `tests/js/modules.test.mjs` vérifie aussi la cohérence des modules ES (imports résolus, aucune variable globale oubliée). Ces tests sont lancés par `python -m unittest` (`tests/test_frontend.py`, ignoré si Node.js est absent ou trop ancien). Ils ne remplacent pas un essai dans le navigateur pour les vues elles-mêmes.

Style : `ruff` (lignes de 130 caractères, apostrophes ; configuration dans `pyproject.toml`). Les dépendances sont dans `requirements*.txt`, que `pyproject.toml` relit.

La CI (GitHub Actions) vérifie les workflows, le lint, les tests et le démarrage des deux variantes de l'image. Une release se publie en poussant un tag : `git tag v1.2.3 && git push origin v1.2.3` construit et publie les images sur `ghcr.io/remi-deher/bunko`.
