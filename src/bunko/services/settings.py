"""Réglages enregistrés, lus et écrits à travers le registre `contracts.settings` : valeurs typées, défauts, bornes."""

from typing import Any

from bunko import db
from bunko.contracts.settings import ALLOWED_SETTINGS, REGISTRY
from bunko.db import connect
from bunko.errors import InvalidInputError


def load_all(c=None) -> dict[str, Any]:
    """Valeur typée de chaque réglage du registre (défaut si absent ou illisible, nombre ramené dans ses bornes)."""
    if c is None:
        with connect() as conn:
            return load_all(conn)
    stored = {r['key']: r['value'] for r in db.list_settings(c)}
    return {key: setting.load(stored.get(key)) for key, setting in REGISTRY.items()}


def interface_values(c) -> dict[str, str]:
    """Réglages de l'interface enregistrés, en texte (l'interface applique ses propres valeurs par défaut)."""
    return {r['key']: r['value'] for r in db.list_settings(c) if r['key'] in ALLOWED_SETTINGS}


def save(c, key: str, value: Any) -> None:
    """Enregistre un réglage du registre ; InvalidInputError si la clé est inconnue ou la valeur non permise."""
    setting = REGISTRY.get(key)
    text = setting.dump(value) if setting is not None else None
    if setting is None or not setting.accepts(text):
        raise InvalidInputError('Réglage invalide.')
    db.save_setting(c, key, text)
