"""Bibliothèques : dossier racine où une série écrit ses images et ses livres, et explorateur de dossiers du serveur.

L'explorateur ne sort jamais des racines autorisées (`BUNKO_LIBRARY_ROOTS`, sinon la racine par défaut) : les chemins sont
résolus (liens symboliques compris) avant d'être comparés aux racines.
"""

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bunko import config, db, sources
from bunko.config import library_root
from bunko.contracts import EventType
from bunko.db import connect
from bunko.errors import ConflictError, InvalidInputError, NotFoundError
from bunko.events import bus

MAX_NAME = 100
FS_ROOT = Path(os.sep)
# Dossiers du système (et du conteneur) jamais proposés ni acceptés quand la racine autorisée est celle du système de fichiers.
SYSTEM_DIRS = frozenset(
    {
        'bin',
        'boot',
        'dev',
        'etc',
        'lib',
        'lib32',
        'lib64',
        'libx32',
        'lost+found',
        'proc',
        'root',
        'run',
        'sbin',
        'sys',
        'usr',
        'var',
    }
)


def root_for_series(url: str) -> Path:
    """Dossier racine de la bibliothèque d'une série. La bibliothèque par défaut suit `library_root()` (donc
    `MANGA_LIBRARY_DIR`), évalué à l'appel ; une série sans rattachement y revient aussi."""
    with connect() as c:
        row = db.series_library(c, url)
    if row is None or row['is_default']:
        return library_root()
    return Path(row['path'])


@dataclass(frozen=True, slots=True)
class SeriesPaths:
    """Dossiers d'une série dans sa bibliothèque : racine de la bibliothèque, images enregistrées et livres créés."""

    root: Path
    images: Path
    books: Path

    @property
    def folders(self) -> tuple[Path, Path]:
        """Dossiers qui contiennent les fichiers de la série (livres puis images)."""
        return self.books, self.images


def series_paths(url: str, root: Path | None = None) -> SeriesPaths:
    """Dossiers d'une série : sa source les place sous la racine de sa bibliothèque (`root`, à défaut celle enregistrée).
    InvalidInputError si l'adresse n'est reconnue par aucune source."""
    _, slug = sources.canon_with_slug(url)
    owner = sources.for_slug(slug)
    base = root if root is not None else root_for_series(url)
    return SeriesPaths(base, owner.images_dir(slug, base), owner.books_dir(slug, base))


# --- Racines autorisées et explorateur ---------------------------------------
def allowed_roots() -> list[Path]:
    """Racines où une bibliothèque peut se trouver : `BUNKO_LIBRARY_ROOTS` (séparées par `:`), sinon la racine du système
    de fichiers (en Docker, celle du conteneur : on y choisit parmi les dossiers montés, comme dans les applications *arr)."""
    raw = os.environ.get('BUNKO_LIBRARY_ROOTS', '')
    roots = [Path(x).expanduser() for x in raw.split(os.pathsep) if x.strip()] or [FS_ROOT]
    return [r.resolve() for r in roots if r.is_absolute()]


def _confined(raw: str, roots: list[str]) -> str:
    """Chemin réel de `raw` (liens symboliques résolus), à l'intérieur de l'un des dossiers `roots` ; InvalidInputError sinon.
    La comparaison se fait sur le chemin normalisé, séparateur final compris : `/data2` n'est pas dans `/data`."""
    if '\0' in raw or not os.path.isabs(raw):
        raise InvalidInputError('Le chemin doit être absolu.')
    real = os.path.realpath(raw)
    probe = os.path.join(real, '')
    for root in roots:
        if probe.startswith(os.path.join(root, '')):
            return probe.rstrip(os.sep) or os.sep
    raise InvalidInputError('Ce dossier est en dehors des racines autorisées.')


def _protected_dirs() -> tuple[Path, ...]:
    return tuple(p.resolve() for p in (config.DATA, config.ROOT, config.SRC, config.WEB))


def _is_system(path: Path, roots: list[Path]) -> bool:
    """Dossier du système (`/etc`, `/usr`…) ou dossier interne de Bunko (`/data`, `/app`)."""
    if FS_ROOT in roots and len(path.parts) > 1 and path.parts[1] in SYSTEM_DIRS:
        return True
    for protected in _protected_dirs():
        if not any(r == protected or r.is_relative_to(protected) for r in roots):
            if path == protected or path.is_relative_to(protected):
                return True
    return False


def _safe_path(raw: str) -> Path:
    """Chemin absolu résolu, à l'intérieur d'une racine autorisée et hors des dossiers système ; InvalidInputError sinon."""
    roots = allowed_roots()
    resolved = Path(_confined(raw, [str(r) for r in roots]))
    if _is_system(resolved, roots):
        raise InvalidInputError('Les dossiers du système ou de l’application ne peuvent pas servir de bibliothèque.')
    return resolved


def _is_listed(path: Path, roots: list[Path]) -> bool:
    """Un sous-dossier n'est proposé que s'il reste dans une racine (liens symboliques compris) et hors des dossiers système."""
    return any(path == r or r in path.parents for r in roots) and not _is_system(path, roots)


def _writable(path: Path) -> bool:
    return os.access(path, os.W_OK | os.X_OK)


def browse(raw: str | None = None) -> dict[str, Any]:
    """Sous-dossiers d'un dossier du serveur ; sans chemin, la liste des racines autorisées."""
    roots = allowed_roots()
    if not raw:
        entries = [{'name': str(r), 'path': str(r)} for r in roots]
        return {'path': None, 'parent': None, 'entries': entries, 'writable': False}
    path = _safe_path(raw)
    if path in roots:  # une racine configurée mais pas encore créée (premier lancement) : on la crée
        path.mkdir(parents=True, exist_ok=True)
    if not path.is_dir():
        raise NotFoundError('Dossier introuvable.')
    try:
        children = [p for p in path.iterdir() if not p.name.startswith('.') and p.is_dir()]
    except OSError:
        raise InvalidInputError('Ce dossier ne peut pas être lu.')
    entries = [{'name': p.name, 'path': str(p.resolve())} for p in children if _is_listed(p.resolve(), roots)]
    entries.sort(key=lambda e: (e['name'].casefold(), e['name']))
    parent = None if path in roots else str(path.parent)
    return {'path': str(path), 'parent': parent, 'entries': entries, 'writable': _writable(path)}


def make_folder(parent: str, name: str) -> dict[str, Any]:
    """Crée un sous-dossier dans un dossier autorisé et renvoie son contenu (vide)."""
    clean = name.strip()
    if not clean or clean in ('.', '..') or clean.startswith('.') or any(ch in clean for ch in '/\\\0'):
        raise InvalidInputError('Nom de dossier invalide.')
    base = _safe_path(parent)
    if not base.is_dir():
        raise NotFoundError('Dossier parent introuvable.')
    candidate = os.path.join(base, clean)
    target = _confined(candidate, [str(base)])
    if target != candidate or os.path.lexists(target):  # un autre nom une fois résolu : lien symbolique
        raise ConflictError('Ce dossier existe déjà.')
    try:
        os.mkdir(target)
    except OSError:
        raise InvalidInputError('Impossible de créer ce dossier (droits insuffisants ?).')
    return browse(target)


# --- Bibliothèques -------------------------------------------------------------
def _view(row) -> dict[str, Any]:
    return {
        'id': row['id'],
        'name': row['name'],
        'path': str(library_root()) if row['is_default'] else row['path'],
        'is_default': bool(row['is_default']),
        'series_count': row['series_count'] if 'series_count' in row.keys() else 0,
    }


def _clean_name(name: str) -> str:
    clean = ' '.join(name.split())
    if not clean:
        raise InvalidInputError('Le nom de la bibliothèque est vide.')
    if len(clean) > MAX_NAME:
        raise InvalidInputError(f'Le nom ne peut pas dépasser {MAX_NAME} caractères.')
    return clean


def _require(c, lid: int):
    row = db.get_library(c, lid)
    if not row:
        raise NotFoundError('Bibliothèque introuvable.')
    return row


def _prepare_path(c, raw: str, ignore_id: int | None = None) -> str:
    """Valide un dossier de bibliothèque (autorisé, créable, inscriptible, ni déjà pris ni imbriqué) et renvoie son chemin résolu."""
    path = _safe_path(raw)
    roots = allowed_roots()
    tmp_root = Path(tempfile.gettempdir()).resolve()
    if path == FS_ROOT or (FS_ROOT in roots and path == tmp_root):
        raise InvalidInputError('Les dossiers du système ou de l’application ne peuvent pas servir de bibliothèque.')
    for protected in _protected_dirs():
        if not any(r == protected or r.is_relative_to(protected) for r in roots) and protected.is_relative_to(path):
            raise InvalidInputError('Ce dossier englobe les fichiers internes de l’application.')
    for other in db.list_libraries(c):
        if other['id'] == ignore_id:
            continue
        other_path = Path(_view(other)['path']).resolve()
        if other_path == path:
            raise ConflictError('Ce dossier est déjà utilisé par une autre bibliothèque.')
        if path.is_relative_to(other_path) or other_path.is_relative_to(path):
            raise ConflictError('Ce dossier chevauche une bibliothèque existante (parent ou sous-dossier).')
    if path.exists() and not path.is_dir():
        raise InvalidInputError('Ce chemin existe mais n’est pas un dossier.')
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        raise InvalidInputError('Impossible de créer ce dossier (droits insuffisants ?).')
    if not _writable(path):
        raise InvalidInputError('Ce dossier n’est pas inscriptible.')
    return str(path)


def _changed() -> None:
    bus.publish(EventType.LIBRARY_UPDATED, {'reason': 'libraries'})


def list_libraries() -> list[dict[str, Any]]:
    with connect() as c:
        return [_view(r) for r in db.list_libraries(c)]


def create_library(name: str, path: str) -> dict[str, Any]:
    clean = _clean_name(name)
    with connect() as c:
        lid = db.create_library(c, clean, _prepare_path(c, path))
        row = db.get_library(c, lid)
    _changed()
    return _view(row)


def update_library(lid: int, name: str | None, path: str | None) -> dict[str, Any]:
    """Renomme une bibliothèque et/ou change son dossier. Le dossier ne change pas tant qu'elle contient des séries
    (leurs fichiers deviendraient introuvables) et celui de la bibliothèque par défaut dépend de `MANGA_LIBRARY_DIR`."""
    with connect() as c:
        row = _require(c, lid)
        new_name = _clean_name(name) if name is not None else row['name']
        new_path = row['path']
        if path is not None and _view(row)['path'] != path:
            if row['is_default']:
                raise ConflictError('Le dossier de la bibliothèque par défaut se règle avec MANGA_LIBRARY_DIR.')
            if db.count_series_in_library(c, lid):
                raise ConflictError('Cette bibliothèque contient des séries : son dossier ne peut plus changer.')
            new_path = _prepare_path(c, path, ignore_id=lid)
        db.update_library(c, lid, new_name, new_path)
        out = next(_view(r) for r in db.list_libraries(c) if r['id'] == lid)
    _changed()
    return out


def delete_library(lid: int) -> dict[str, bool]:
    """Retire la bibliothèque de la base. Ses fichiers ne sont jamais touchés."""
    with connect() as c:
        row = _require(c, lid)
        if row['is_default']:
            raise ConflictError('La bibliothèque par défaut ne peut pas être supprimée.')
        if db.count_series_in_library(c, lid):
            raise ConflictError('Cette bibliothèque contient des séries : déplacez-les ou retirez-les d’abord.')
        db.delete_library(c, lid)
    _changed()
    return {'ok': True}


def require_library(lid: int) -> None:
    with connect() as c:
        _require(c, lid)


def assign_series(url: str, lid: int) -> None:
    """Rattache une série à une bibliothèque, tant qu'elle n'a aucun fichier (images ou livres) ni tâche active :
    ses fichiers ne sont jamais déplacés. ConflictError sinon."""
    u = sources.canon(url)
    with connect() as c:
        _require(c, lid)
        series = db.get_series(c, u)
        if not series:
            raise NotFoundError('Série non enregistrée.')
        if series['library_id'] == lid:
            return
        if db.has_active_jobs(c, u):
            raise ConflictError('Une tâche de téléchargement est active pour cette série.')
        for folder in series_paths(u).folders:
            if folder.is_dir() and any(folder.iterdir()):
                raise ConflictError('Cette série a déjà des fichiers : elle ne peut pas changer de bibliothèque.')
        db.set_series_library(c, u, lid)
    bus.publish(EventType.LIBRARY_UPDATED, {'reason': 'series', 'url': u})
