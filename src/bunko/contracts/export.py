"""Exporte les contrats partagés vers l'interface : `python -m bunko.contracts.export` (ou `--check`).

Écrit `frontend/src/lib/contracts.js` : les valeurs des énumérations métier, les réglages autorisés, les bornes des
formulaires et les options par défaut d'un téléchargement. L'interface ne recopie aucune de ces valeurs : elle importe ce
fichier, versionné avec le code et vérifié par les tests (`--check` échoue s'il n'est plus à jour)."""

import argparse
import json
import re
import sys
from dataclasses import asdict
from enum import StrEnum
from pathlib import Path

from bunko.contracts import enums, limits, settings
from bunko.contracts.requests import JobIn
from bunko.naming import VOLUME_BASE

TARGET = Path(__file__).resolve().parents[3] / 'frontend' / 'src' / 'lib' / 'contracts.js'

ENUMS: dict[type[StrEnum], str] = {
    enums.Format: 'Formats de fichier d’un téléchargement.',
    enums.Lecture: 'Sens de lecture des livres créés.',
    enums.Grouping: 'Regroupement des chapitres en livres.',
    enums.LibraryLayout: 'Rangement des fichiers d’une bibliothèque (nouvelles séries).',
    enums.ReadKind: 'Ce que la visionneuse ouvre : livre, images enregistrées ou aperçu en ligne.',
    enums.BookKind: 'Nature d’un livre présent sur le disque.',
    enums.JobStatus: 'États d’une tâche de téléchargement.',
    enums.ChapterState: 'États d’un chapitre (ou d’un volume) dans une fiche.',
    enums.RefreshStatus: 'États d’une actualisation de la liste des chapitres.',
    enums.RefreshPhase: 'Étapes d’une actualisation en cours.',
    enums.EventType: 'Événements du flux temps réel /api/events.',
}

# Nom JavaScript → bornes (`min`, `max`, `default`).
LIMITS = {
    'batchSize': limits.BATCH_SIZE,
    'followIntervalHours': limits.FOLLOW_INTERVAL_HOURS,
    'followMaxChapters': limits.FOLLOW_MAX_CHAPTERS,
    'passwordLength': limits.PASSWORD_LENGTH,
    'readerPage': limits.READER_PAGE,
    'seenCount': limits.SEEN_COUNT,
}


IDENTIFIER = re.compile(r'[A-Za-z_$][A-Za-z0-9_$]*')


def _key(key: str) -> str:
    return key if IDENTIFIER.fullmatch(key) else _js(key)


def _js(value, top: bool = False) -> str:
    """Littéral JavaScript figé (`Object.freeze`) à tous les niveaux ; un objet de premier niveau a une entrée par ligne."""
    if isinstance(value, dict):
        items = [f'{_key(k)}: {_js(v)}' for k, v in value.items()]
        if top:
            return 'Object.freeze({\n' + ''.join(f'  {item},\n' for item in items) + '})'
        return 'Object.freeze({ ' + ', '.join(items) + ' })'
    if isinstance(value, list | tuple):
        return f'Object.freeze([{", ".join(_js(v) for v in value)}])'
    if isinstance(value, str):
        return "'" + value.replace('\\', '\\\\').replace("'", "\\'") + "'"
    return json.dumps(value)


def _const(name: str, value, doc: str) -> str:
    return f'// {doc}\nexport const {name} = {_js(value, top=True)};\n'


def render() -> str:
    defaults = {name: JobIn.model_fields[name].default for name in ('format', 'lecture', 'grouping')}
    parts = [
        '// Fichier généré par `python -m bunko.contracts.export` à partir de src/bunko/contracts : ne pas modifier à la main.\n'
        '// Valeurs échangées avec le serveur (énumérations métier, réglages, bornes des formulaires).\n',
    ]
    for enum, doc in ENUMS.items():
        parts.append(_const(enum.__name__, {m.name: m.value for m in enum}, doc))
    parts += [
        _const('ACTIVE_JOB_STATUSES', list(enums.ACTIVE_JOB_STATUSES), 'Tâches encore actives (en attente ou en cours).'),
        _const(
            'RETRYABLE_JOB_STATUSES', list(enums.RETRYABLE_JOB_STATUSES), 'Tâches que « Reprendre » ou « Réessayer » relance.'
        ),
        _const('CHAPTER_STATE_RANK', list(enums.CHAPTER_STATE_RANK), 'États de chapitre, du meilleur au moins bon.'),
        _const(
            'SETTINGS', {k: list(v) for k, v in settings.ALLOWED_SETTINGS.items()}, 'Réglages de l’interface et leurs valeurs.'
        ),
        _const('LIMITS', {k: asdict(v) for k, v in LIMITS.items()}, 'Bornes des formulaires (validées aussi par le serveur).'),
        _const('JOB_DEFAULTS', {**defaults, 'size': limits.BATCH_SIZE.default}, 'Options par défaut d’un téléchargement.'),
        _const('VOLUME_BASE', int(VOLUME_BASE), 'Clé d’un volume parmi les chapitres : VOLUME_BASE + numéro (bunko.naming).'),
    ]
    return '\n'.join(parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='python -m bunko.contracts.export', description=__doc__.splitlines()[0])
    parser.add_argument('--check', action='store_true', help='échoue si le fichier généré n’est pas à jour')
    args = parser.parse_args(argv)
    content = render()
    if args.check:
        if not TARGET.is_file() or TARGET.read_text(encoding='utf-8') != content:
            print(f'{TARGET} n’est pas à jour : lancez « python -m bunko.contracts.export ».', file=sys.stderr)
            return 1
        return 0
    TARGET.write_text(content, encoding='utf-8')
    print(f'Écrit : {TARGET}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
