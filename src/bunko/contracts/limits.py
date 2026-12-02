"""Bornes et valeurs par défaut partagées par la validation du serveur et les formulaires de l'interface.

Une seule définition : les contrats Pydantic, les services et `frontend/src/lib/contracts.js` (généré par
`python -m bunko.contracts.export`) les lisent ici."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Bounds:
    min: int
    max: int
    default: int | None = None


BATCH_SIZE = Bounds(1, 1000, default=10)  # chapitres par livre avec le regroupement « lots »
FOLLOW_INTERVAL_HOURS = Bounds(1, 168, default=6)  # écart entre deux vérifications d'une série suivie
FOLLOW_MAX_CHAPTERS = Bounds(1, 200, default=20)  # plafond du téléchargement automatique, par actualisation
PASSWORD_LENGTH = Bounds(8, 256)
READER_PAGE = Bounds(0, 100_000)  # page mémorisée dans la progression de lecture
SEEN_COUNT = Bounds(0, 100_000)  # nombre de chapitres déjà vus d'une série
URL_LENGTH = 2000  # longueur maximale d'une adresse de série enregistrée dans l'état de l'interface
