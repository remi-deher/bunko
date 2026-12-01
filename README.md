<div align="center">

# Bunko

**Bibliothèque de mangas auto-hébergée.**<br>
Recherche, téléchargement, lecture et suivi des nouveaux chapitres.

[![CI](https://github.com/remi-deher/bunko/actions/workflows/ci.yml/badge.svg)](https://github.com/remi-deher/bunko/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/remi-deher/bunko?include_prereleases)](https://github.com/remi-deher/bunko/releases)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab.svg)
![Docker](https://img.shields.io/badge/docker-ghcr.io-2496ed.svg)

[Démarrage rapide](#démarrage-rapide) ·
[Fonctionnalités](#fonctionnalités) ·
[Configuration](docs/configuration.md) ·
[Documentation](#documentation)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/bibliotheque-dark.png">
  <img src="docs/images/bibliotheque-light.png" alt="Bibliothèque de Bunko : couvertures, nouveaux chapitres et reprise de la lecture" width="820">
</picture>

</div>

> **Avertissement.** Bunko est un outil à usage personnel. L'utilisateur est responsable du respect des conditions d'utilisation des sites interrogés et des droits d'auteur des œuvres téléchargées.

## Présentation

Bunko centralise la recherche, le téléchargement et la lecture de mangas dans une application web unique, hébergée sur votre propre machine. Les données (base SQLite, couvertures, livres) restent locales ; aucun compte externe n'est requis.

Sources prises en charge : Mangas Origines, EpsilonSoft, MangaDex (chapitres français hébergés par le site) et Sushi-Scan. Les sources qui publient des volumes (Sushi-Scan, Mangas Origines) les exposent à côté des chapitres. D'autres sites peuvent être ajoutés sous la forme de modules (voir [Ajouter une source](docs/sources.md)).

## Fonctionnalités

| Domaine | Description |
| --- | --- |
| Recherche | Interrogation de plusieurs sources en parallèle. |
| Téléchargement | Formats CBZ et PDF, par chapitre, par lots ou en un seul livre. File de tâches avec progression, annulation et reprise. |
| Lecture | Visionneuse intégrée : défilement vertical ou page par page, sens de lecture manga, signets et progression. |
| Bibliothèques | Plusieurs bibliothèques, chacune dans son dossier, choisi avec un explorateur de dossiers (comme dans Radarr ou Sonarr). |
| Groupes | Réunion d'une même série présente sur plusieurs sources en une fiche unifiée, avec téléchargement réparti. |
| Suivi | Actualisation périodique des séries suivies, signalement des nouveaux chapitres, téléchargement automatique facultatif. |
| Sécurité | Authentification par mot de passe, session signée, limitation des tentatives de connexion. |

## Aperçu

<table>
  <tr>
    <td width="50%" align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/serie-dark.png">
  <img src="docs/images/serie-light.png" alt="Fiche d'une série : chapitres, état de téléchargement, réglages" width="400">
</picture>

<sub><b>Fiche série</b> : chapitres, état, téléchargement</sub>

</td>
    <td width="50%" align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/telechargements-dark.png">
  <img src="docs/images/telechargements-light.png" alt="File de téléchargements avec progression et historique" width="400">
</picture>

<sub><b>Téléchargements</b> : progression, reprise, erreurs</sub>

</td>
  </tr>
</table>

Captures d'une instance réelle (séries Mangas Origines, quelques chapitres téléchargés). Les couvertures appartiennent à leurs ayants droit. L'interface suit le thème clair ou sombre du navigateur.

## Démarrage rapide

Prérequis : Docker avec le plugin Compose.

```yaml
# compose.yaml
services:
  bunko:
    image: ghcr.io/remi-deher/bunko:latest   # ou :slim (sans navigateur)
    init: true
    restart: unless-stopped
    shm_size: 1gb                             # nécessaire à Chrome (EpsilonSoft)
    security_opt: ["seccomp:unconfined"]      # bac à sable de Chrome
    sysctls: {net.ipv6.conf.all.disable_ipv6: "1"}   # sortie en IPv4 : Cloudflare accepte mieux le navigateur
    ports: ["127.0.0.1:8000:8000"]
    environment:
      PUID: "1000"                            # uid de l'utilisateur propriétaire des fichiers (`id -u`)
      PGID: "1000"                            # gid correspondant (`id -g`)
      # BUNKO_PASSWORD: "choisissez-un-mot-de-passe"   # sinon : assistant au premier accès
    volumes:
      - ./data:/data                          # base SQLite, couvertures
      - ./library:/library                    # images et livres (bibliothèque par défaut)
      # - /mnt/disque2/bd:/bd                 # autre bibliothèque : voir docs/bibliotheques.md
```

```bash
docker compose up -d
docker compose logs bunko    # affiche le mot de passe généré au premier démarrage, s'il n'a pas été défini
```

L'interface est disponible sur http://127.0.0.1:8000.

> **Sécurité.** Bunko ne doit pas être exposé directement sur Internet. Placez-le derrière un proxy HTTPS : voir [Déploiement](docs/deploiement.md).

| Image | Contenu | Taille | Sources |
| --- | --- | --- | --- |
| `latest`, `x.y.z` | Google Chrome et Weston inclus | environ 1,8 Go | Mangas Origines, EpsilonSoft, MangaDex, Sushi-Scan |
| `slim`, `x.y.z-slim` | sans navigateur | environ 250 Mo | Mangas Origines, MangaDex, Sushi-Scan |

<details>
<summary><b>Installation depuis les sources</b></summary>

Prérequis : Python 3.12 ou plus récent. EpsilonSoft nécessite en outre Chrome (ou Chromium) et Weston, utilisés hors écran.

```bash
git clone https://github.com/remi-deher/bunko.git && cd bunko
python -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-browser.txt -e .
.venv/bin/bunko --port 8000
```

La base est créée dans `data/` et les téléchargements dans `library/` (variable `MANGA_LIBRARY_DIR` pour changer d'emplacement). Au premier accès, un assistant fait choisir le mot de passe (voir [Configuration](docs/configuration.md#mot-de-passe)).

</details>

<details>
<summary><b>Déploiement sur TrueNAS SCALE</b></summary>

Collez [`deploy/truenas/compose.yaml`](deploy/truenas/compose.yaml) dans *Apps → Custom App → Install via YAML*, puis adaptez `PUID`, `PGID` et les deux chemins de datasets. Détails : [Déploiement](docs/deploiement.md).

</details>

## Architecture

```mermaid
flowchart LR
    UI["Interface web<br/>(Preact + Vite)"] -->|HTTP + SSE| API["api/<br/>routeurs FastAPI"]
    API --> SVC["services/<br/>logique métier"]
    SVC --> DB[("SQLite<br/>db.py")]
    SVC --> SRC["sources/<br/>un module par site"]
    SVC --> DL["download/<br/>moteur CBZ / PDF"]
    SRC --> BR["browser/<br/>Chrome hors écran"]
```

Les dépendances sont orientées dans un seul sens : `api → services → db / sources / download`. Toutes les requêtes SQL sont regroupées dans `db.py`. Les services lèvent des erreurs métier typées, que la couche API traduit en codes HTTP. Chaque site est un module indépendant. Voir [Architecture](docs/architecture.md).

## Documentation

| Page | Contenu |
| --- | --- |
| [Utilisation](docs/utilisation.md) | Parcours, recherche, couvertures et visionneuse |
| [Bibliothèques](docs/bibliotheques.md) | Plusieurs bibliothèques, explorateur de dossiers, montages Docker |
| [Groupes](docs/groupes.md) | Séries présentes sur plusieurs sources |
| [Suivi automatique](docs/suivi-automatique.md) | Nouveaux chapitres, réglages, API |
| [Configuration](docs/configuration.md) | Variables d'environnement, authentification, reprise d'un ancien suivi |
| [Déploiement](docs/deploiement.md) | Docker, proxy HTTPS, TrueNAS |
| [Architecture](docs/architecture.md) | Couches, composants réutilisables |
| [Interface](docs/interface.md) | Composants, échelle de valeurs, ajout d'une page |
| [Ajouter une source](docs/sources.md) | Écriture du module d'un nouveau site |
| [Développement](docs/developpement.md) | Tests, style, intégration continue, publication |

## Contribution

```bash
.venv/bin/pip install -r requirements.txt -r requirements-browser.txt -r requirements-dev.txt -e .
.venv/bin/python -m unittest discover -s tests      # tests Python
node --test tests/js/*.test.mjs                     # tests de l'interface (Node.js 22.7 ou plus récent)
(cd frontend && npm ci && npm run build)            # construction de l'interface (frontend/dist/)
.venv/bin/ruff check src tests && .venv/bin/ruff format --check src tests
```

Les contributions sont les bienvenues : voir [Développement](docs/developpement.md). Pour signaler une vulnérabilité, consultez [SECURITY.md](SECURITY.md).

## Licence

Distribué sous licence [MIT](LICENSE).
