<div align="center">

# 📚 Bunko

**Votre bibliothèque de mangas, auto-hébergée.**<br>
Cherchez, téléchargez, lisez, et laissez Bunko surveiller les nouveaux chapitres.

[![CI](https://github.com/remi-deher/bunko/actions/workflows/ci.yml/badge.svg)](https://github.com/remi-deher/bunko/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/remi-deher/bunko?include_prereleases)](https://github.com/remi-deher/bunko/releases)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab.svg)
![Docker](https://img.shields.io/badge/docker-ghcr.io-2496ed.svg)

[Démarrage rapide](#-démarrage-rapide) ·
[Fonctionnalités](#-fonctionnalités) ·
[Configuration](docs/configuration.md) ·
[Documentation](#-documentation)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/bibliotheque-dark.png">
  <img src="docs/images/bibliotheque-light.png" alt="Bibliothèque de Bunko : couvertures, nouveaux chapitres et reprise de la lecture" width="820">
</picture>

</div>

> [!NOTE]
> Bunko est un outil personnel. Vous êtes responsable du respect des conditions d'utilisation des sites interrogés et des droits d'auteur des œuvres téléchargées.

## ✨ Fonctionnalités

| | |
| --- | --- |
| 🔎 **Recherche** | Plusieurs sources interrogées en parallèle : Mangas Origines et EpsilonSoft. |
| 📥 **Téléchargement** | CBZ et/ou PDF, par chapitre, par lots ou en un seul livre. File de tâches avec progression, annulation et reprise. |
| 📖 **Lecture** | Visionneuse intégrée : défilement ou page par page, sens manga, signets et progression. |
| 🔗 **Groupes** | Une série présente sur deux sites devient une fiche unifiée, avec téléchargement réparti. |
| 🔔 **Suivi** | Actualisation périodique, nouveaux chapitres signalés, téléchargement automatique facultatif. |
| 🔒 **Sécurité** | Mot de passe, session signée, limitation des essais. Tout reste chez vous (SQLite, pas de compte externe). |

## 🖼️ Aperçu

<table>
  <tr>
    <td width="50%" align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/serie-dark.png">
  <img src="docs/images/serie-light.png" alt="Fiche d'une série : chapitres, état de téléchargement, réglages" width="400">
</picture>

<sub><b>Fiche série</b> · chapitres, état, téléchargement</sub>

</td>
    <td width="50%" align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/telechargements-dark.png">
  <img src="docs/images/telechargements-light.png" alt="File de téléchargements avec progression et historique" width="400">
</picture>

<sub><b>Téléchargements</b> · progression, reprise, erreurs</sub>

</td>
  </tr>
  <tr>
    <td colspan="2" align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/lecteur-dark.png">
  <img src="docs/images/lecteur-light.png" alt="Visionneuse intégrée en défilement vertical" width="560">
</picture>

<sub><b>Lecteur</b> · défilement ou page par page, sens manga</sub>

</td>
  </tr>
</table>

> Captures réalisées avec une bibliothèque de démonstration fictive ; l'interface suit le thème clair ou sombre de votre navigateur.

## 🚀 Démarrage rapide

Prérequis : Docker avec le plugin Compose.

```yaml
# compose.yaml
services:
  bunko:
    image: ghcr.io/remi-deher/bunko:latest   # ou :slim (sans navigateur)
    init: true
    restart: unless-stopped
    shm_size: 1gb                             # nécessaire à Chromium (EpsilonSoft)
    ports: ["127.0.0.1:8000:8000"]
    environment:
      PUID: "1000"                            # votre uid (`id -u`) ; PGID : `id -g`
      PGID: "1000"
      # BUNKO_PASSWORD: "choisissez-un-mot-de-passe"
    volumes:
      - ./data:/data                          # base SQLite, couvertures
      - ./library:/library                    # images et livres
```

```bash
docker compose up -d
docker compose logs bunko    # mot de passe généré au premier démarrage, si vous n'en avez pas défini
```

Ouvrez **http://127.0.0.1:8000**.

> [!WARNING]
> N'exposez pas Bunko directement sur Internet. Placez-le derrière un proxy HTTPS : voir [Déploiement](docs/deploiement.md).

| Image | Contenu | Taille | Sources |
| --- | --- | --- | --- |
| `latest`, `x.y.z` | Chromium + Weston | ~1,8 Go | Mangas Origines, EpsilonSoft |
| `slim`, `x.y.z-slim` | sans navigateur | ~250 Mo | Mangas Origines |

<details>
<summary><b>Installer depuis les sources</b></summary>

Prérequis : Python 3.12+. Pour EpsilonSoft : Chromium (ou Chrome) et Weston, utilisés hors écran.

```bash
git clone https://github.com/remi-deher/bunko.git && cd bunko
python -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-browser.txt -e .
.venv/bin/bunko --port 8000
```

La base est dans `data/`, les téléchargements dans `~/Mangas` (`MANGA_LIBRARY_DIR` pour changer). Le mot de passe généré est écrit dans `data/.password`.

</details>

<details>
<summary><b>Déployer sur TrueNAS SCALE</b></summary>

Collez [`deploy/truenas/compose.yaml`](deploy/truenas/compose.yaml) dans *Apps → Custom App → Install via YAML*, puis adaptez `PUID`/`PGID` et les deux chemins de datasets. Détails : [Déploiement](docs/deploiement.md).

</details>

## 🧩 Architecture

```mermaid
flowchart LR
    UI["Interface web<br/>(modules ES, sans build)"] -->|HTTP + SSE| API["api/<br/>routeurs FastAPI"]
    API --> SVC["services/<br/>logique métier"]
    SVC --> DB[("SQLite<br/>db.py")]
    SVC --> SRC["sources/<br/>un module par site"]
    SVC --> DL["download/<br/>moteur CBZ / PDF"]
    SRC --> BR["browser/<br/>Chromium hors écran"]
```

Les dépendances vont dans un seul sens, `api → services → db / sources / download`. Tout le SQL est dans `db.py`, les services lèvent des erreurs métier typées que l'API traduit en codes HTTP, et chaque site est un module indépendant. Voir [Architecture](docs/architecture.md).

## 📖 Documentation

| Page | Contenu |
| --- | --- |
| [Utilisation](docs/utilisation.md) | Parcours, recherche, couvertures et visionneuse |
| [Groupes](docs/groupes.md) | Séries présentes sur plusieurs sources |
| [Suivi automatique](docs/suivi-automatique.md) | Nouveaux chapitres, réglages, API |
| [Configuration](docs/configuration.md) | Variables d'environnement, authentification |
| [Déploiement](docs/deploiement.md) | Docker, proxy HTTPS, TrueNAS |
| [Architecture](docs/architecture.md) | Couches, composants réutilisables |
| [Ajouter une source](docs/sources.md) | Écrire le module d'un nouveau site |
| [Développement](docs/developpement.md) | Tests, style, CI, publication |

## 🛠️ Contribuer

```bash
.venv/bin/pip install -r requirements.txt -r requirements-browser.txt -r requirements-dev.txt -e .
.venv/bin/python -m unittest discover -s tests      # tests Python
node --test tests/js/*.test.mjs                     # tests de l'interface (Node 22.7+)
.venv/bin/ruff check src tests && .venv/bin/ruff format --check src tests
```

Les PR sont les bienvenues : voir [Développement](docs/developpement.md). Pour signaler une faille, voir [SECURITY.md](SECURITY.md).

## 📄 Licence

[MIT](LICENSE)
