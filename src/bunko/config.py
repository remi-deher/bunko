"""Chemins et variables d'environnement communs à toute l'application.

Chaque variable lue par Bunko est déclarée une fois dans `ENVIRONMENT` (nom, valeur par défaut, rôle) et lue par les
accesseurs `env*`, toujours au moment de l'appel : un changement d'environnement (tests, `MANGA_LIBRARY_DIR`) est vu
aussitôt. Lire une variable non déclarée est une erreur ; `tests/test_config.py` vérifie aussi que chaque variable
publique est décrite dans docs/configuration.md."""

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # racine du projet (données, frontend/)
SRC = Path(__file__).resolve().parents[1]  # dossier à mettre dans PYTHONPATH des sous-processus


@dataclass(frozen=True, slots=True)
class EnvVar:
    name: str
    default: str | None  # None : absente par défaut
    role: str
    public: bool = True  # False : réservée aux tests (non documentée)


ENVIRONMENT: dict[str, EnvVar] = {
    v.name: v
    for v in (
        # Serveur et fichiers
        EnvVar('BUNKO_HOST', '127.0.0.1', 'adresse d’écoute du serveur'),
        EnvVar('BUNKO_PORT', '8000', 'port du serveur'),
        EnvVar('BUNKO_WEB_DIR', None, 'dossier de l’interface construite (défaut : frontend/dist)'),
        EnvVar('MANGA_DATA', None, 'dossier des données (défaut : data/ à la racine du projet)'),
        EnvVar('MANGA_LIBRARY_DIR', None, 'dossier de la bibliothèque par défaut (défaut : library/)'),
        EnvVar('BUNKO_LIBRARY_ROOTS', '', 'racines autorisées pour les bibliothèques, séparées par « : » (défaut : /)'),
        # Authentification (lues par `auth.AuthConfig.from_env`, qui reçoit l'environnement en paramètre)
        EnvVar('BUNKO_AUTH', 'on', 'off désactive l’authentification'),
        EnvVar('BUNKO_PASSWORD', '', 'mot de passe imposé'),
        EnvVar('BUNKO_PASSWORD_FILE', None, 'fichier contenant le mot de passe imposé'),
        EnvVar('BUNKO_SECRET', '', 'clé de signature des sessions (défaut : générée dans les données)'),
        EnvVar('BUNKO_SESSION_DAYS', '30', 'durée d’une session, en jours'),
        EnvVar('BUNKO_COOKIE_SECURE', 'auto', 'cookie réservé à HTTPS : 1, 0 ou auto'),
        EnvVar('BUNKO_TRUST_PROXY', '', '1 : la limitation d’essais lit X-Forwarded-For'),
        # Tâches et navigateurs
        EnvVar('BUNKO_JOB_IDLE_TIMEOUT', '600', 'secondes sans sortie avant l’arrêt forcé d’une tâche'),
        EnvVar('BUNKO_SEARCH_IDLE', '600', 'secondes d’inactivité avant la fermeture d’un navigateur persistant'),
        EnvVar('BUNKO_CHROME', None, 'chemin du navigateur (défaut : détection automatique)'),
        EnvVar('BUNKO_CHROME_ARGS', '', 'arguments supplémentaires du navigateur'),
        EnvVar('BUNKO_SOFTWARE_GL', None, '1 : WebGL émulé, 0 : GPU (défaut : selon /dev/dri)'),
        EnvVar(
            'BUNKO_CAPTURE_HEIGHT',
            None,
            'hauteur de fenêtre (px) pour les téléchargements EpsilonSoft ; défaut : celle de l’écran',
        ),
        EnvVar('BUNKO_BROWSER_PROFILE', '', 'racine des profils du navigateur ; off les désactive'),
        EnvVar('MANGA_BOTA_VENV', None, 'environnement Python séparé contenant Botasaurus'),
        # Remplacements pour les tests
        EnvVar('MANGA_SCRIPT', None, 'script qui remplace le téléchargeur', public=False),
        EnvVar('MANGA_LOOKUP', None, 'script qui remplace le worker de recherche', public=False),
    )
}

# Variables dont le nom se termine par le slug d'une série (voir `series_override`).
SERIES_OVERRIDE_PREFIXES = ('MANGA_IMAGES_DIR', 'MANGA_BOOKS_DIR')

TRUE_VALUES = ('1', 'true', 'yes', 'on')


def env(name: str) -> str | None:
    """Valeur de la variable déclarée `name`, sinon sa valeur par défaut (None si elle n'en a pas)."""
    return os.environ.get(name, ENVIRONMENT[name].default)


def env_flag(name: str) -> bool:
    return (env(name) or '').strip().lower() in TRUE_VALUES


def env_int(name: str) -> int:
    """Entier ; une valeur illisible donne la valeur par défaut."""
    try:
        return int(env(name))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return int(ENVIRONMENT[name].default)  # type: ignore[arg-type]


def env_float(name: str) -> float:
    """Nombre ; une valeur illisible donne la valeur par défaut."""
    try:
        return float(env(name))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return float(ENVIRONMENT[name].default)  # type: ignore[arg-type]


# Interface construite par Vite (`cd frontend && npm run build`).
WEB = Path(env('BUNKO_WEB_DIR') or ROOT / 'frontend' / 'dist')

DATA = Path(env('MANGA_DATA') or ROOT / 'data')
DATA.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA / 'bibliotheque.sqlite3'
COVERS = DATA / 'covers'


def library_root() -> Path:
    """Dossier racine de stockage des mangas (`MANGA_LIBRARY_DIR`, sinon `library/` à la racine du projet, évalué à l'appel)."""
    override = env('MANGA_LIBRARY_DIR')
    return Path(override) if override else ROOT / 'library'


def series_override(prefix: str, slug: str) -> Path | None:
    """Dossier imposé pour une série par `<prefix>_<SLUG>` (tirets remplacés par des soulignés), sinon None."""
    assert prefix in SERIES_OVERRIDE_PREFIXES, prefix
    value = os.environ.get(f'{prefix}_{slug.upper().replace("-", "_")}')
    return Path(value) if value else None
