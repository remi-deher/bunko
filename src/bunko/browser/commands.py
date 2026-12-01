"""Commandes du worker persistant d'une source (`python -m bunko.browser.worker serve <source>`), partagées par le worker et
son client : une ligne JSON {"id", "cmd", "q"} par demande."""

from enum import StrEnum


class WorkerCommand(StrEnum):
    SEARCH = 'search'  # q : texte de la recherche → résultats
    WARM = 'warm'  # prépare le navigateur (passe la vérification du site)
    CHAPTERS = 'chapters'  # q : adresse de la série → liste des chapitres, titre, couverture
    CAPTURE = 'capture'  # q : {"page", "folder"} en JSON → planches capturées pour l'aperçu
    IMAGE = 'image'  # q : {"url", "path", "max_bytes"} en JSON → image écrite dans `path`
    CANCEL = 'cancel'  # {"target": id} : interrompt la demande en cours, sans fermer le navigateur
