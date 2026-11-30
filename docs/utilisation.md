# Utilisation

Le parcours de l'interface, la recherche et la lecture.

## Parcours

Découvrir (recherche sur les deux sources, avec l'état de chaque source) → fiche série (couverture, chapitres, filtre, plage « 1-20 », « Nouveaux chapitres », résumé des choix) → Téléchargements (progression, Annuler / Reprendre / Réessayer, détails techniques) → Livres créés (sur la fiche et dans la bibliothèque).

L'état d'un chapitre n'est « Téléchargé » que si le suivi enregistré le confirme **et** que le fichier existe ; un fichier seul est signalé « À vérifier ». Deux colonnes sont ajoutées automatiquement à SQLite au premier lancement (`series.cover`, `jobs.progress`), sans toucher aux données existantes.

## Premier lancement et paramètres

Au premier accès, un assistant fait choisir le mot de passe de l'interface (sauf si `BUNKO_PASSWORD` est défini). La page **Paramètres** regroupe ensuite la section **Sécurité** (changer le mot de passe, se déconnecter) et l'**Affichage** (thème automatique, clair ou sombre). Détails : [Configuration](configuration.md#mot-de-passe).

## Bibliothèques

Les séries peuvent être rangées dans plusieurs dossiers, chacun correspondant à une bibliothèque : voir [Bibliothèques](bibliotheques.md).

## Recherche

Chaque source est interrogée séparément (`GET /api/search/mangas-origines` et `/api/search/epsilonsoft`) et l'interface affiche chaque colonne dès qu'elle est prête. Mangas Origines passe par une simple requête HTTP (< 1 s). EpsilonSoft impose un navigateur (Cloudflare refuse les requêtes directes) : un processus `python -m bunko.browser.worker serve` garde ce navigateur ouvert, ce qui évite de repasser la vérification à chaque recherche (~11 s avant, ~1 s ensuite). Il est préchauffé en arrière-plan dès l'ouverture de « Découvrir » (`POST /api/search/warmup`) et se ferme seul après 10 minutes d'inactivité (`BUNKO_SEARCH_IDLE`, en secondes). Les résultats sont gardés 5 minutes en mémoire ; relancer la même requête les rafraîchit. Le premier passage Cloudflare reste imposé par le site et varie (de ~8 s à près d'une minute).

## Couvertures et visionneuse

Les couvertures sont copiées dans `data/covers/` lors du chargement ou de l'actualisation d'une série (repli sur l'adresse distante si la copie échoue). La visionneuse lit les livres CBZ (défilement ou page par page, sens manga détecté, signets de chapitres), les PDF (lecteur du navigateur) et les images enregistrées. L'**aperçu** d'un chapitre non téléchargé est disponible pour Mangas Origines uniquement ; pour EpsilonSoft, seul le lien vers la source est proposé. Les adresses de chapitres sont enregistrées à l'actualisation : actualisez une série ancienne pour obtenir les liens.
