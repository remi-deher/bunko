"""Exceptions métier portées par les services ; la couche API les convertit en réponses HTTP."""


class AppError(Exception):
    """Erreur métier de base de Bunko (indépendante du transport HTTP)."""

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class InvalidInputError(AppError):
    """Paramètre, adresse ou option invalide."""


class NotFoundError(AppError):
    """Ressource demandée introuvable."""

    @classmethod
    def series(cls) -> 'NotFoundError':
        """Série absente de la base (message commun à tous les services)."""
        return cls('Série non enregistrée.')


class ConflictError(AppError):
    """Conflit avec l'état courant (doublon, tâche active ou liste incomplète)."""


class ResourceTooLargeError(AppError):
    """Ressource dépassant la limite de taille autorisée."""


class CooldownError(AppError):
    """Délai d'attente imposé après plusieurs échecs consécutifs ; `retry_after` (secondes) est renvoyé dans l'en-tête
    `Retry-After` de la réponse 429."""

    def __init__(self, detail: str, retry_after: int | None = None):
        super().__init__(detail)
        self.retry_after = retry_after


class CorruptedDataError(AppError):
    """Fichier local illisible ou archive endommagée."""


class UnsupportedCapabilityError(AppError):
    """Fonctionnalité non prise en charge par cette source."""


class SourceUnavailableError(AppError):
    """Échec ou réponse invalide d'une source distante."""


class SourceTimeoutError(SourceUnavailableError):
    """Délai dépassé lors de l'interrogation d'une source distante."""
