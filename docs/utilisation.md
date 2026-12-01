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

L’interface interroge chaque source séparément (`GET /api/search/mangas-origines`, `GET /api/search/epsilonsoft` et `GET /api/search/mangadex` et `GET /api/search/sushiscan`) et affiche les résultats dès leur arrivée. Mangas Origines utilise une requête HTTP. Pour EpsilonSoft, Bunko ouvre la bibliothèque dans le navigateur et reprend les correspondances du site par titre, auteur ou artiste. Par exemple, chercher « Da Wul » permet de trouver *Dungeon Reset*. Si Cloudflare refuse l’accès ou si les résultats ne se chargent pas à temps, la colonne EpsilonSoft affiche une erreur. MangaDex passe par son API officielle : seules les séries qui ont encore des chapitres français hébergés par le site sont proposées, et les chapitres à lien externe ou planifiés sont ignorés. Sushi-Scan est lu en HTTP simple ; son catalogue mêle chapitres et volumes (tomes entiers), et seuls les chapitres sont gérés, car les numéros de volumes entreraient en collision avec ceux des chapitres.

À l’ouverture de « Découvrir », `POST /api/search/warmup` prépare le navigateur en arrière-plan. Le processus garde la session ouverte entre les recherches et se ferme après 10 minutes d’inactivité (`BUNKO_SEARCH_IDLE`, en secondes). Bunko conserve les recherches réussies en mémoire pendant 5 minutes. Relancer la même requête depuis l’interface les rafraîchit.

### Recréer un livre

Un livre de chapitre dont le CBZ n'a qu'une seule planche est signalé sur la fiche (« Une seule page : chapitre probablement incomplet »), avec un bouton « Recréer » par livre et un bouton « Recréer ces N livres ». Cela concerne surtout les chapitres téléchargés avant la version 1.4.2 depuis Mangas Origines, en lecture « page par page ». Un chapitre vraiment très court reste possible : vérifiez-le avant de le recréer.

« Recréer » lance une tâche normale avec l'option `replace` (`POST /api/jobs`, série seule, pas un groupe) : le téléchargeur reçoit `--remplacer`, reprend les planches déjà enregistrées, retélécharge les manquantes et remplace le livre existant, dans le même format que l'ancien. Le sens de lecture est celui de votre dernier téléchargement de la série. Sans cette option, un livre déjà présent est toujours conservé.

## Couvertures et visionneuse

Les couvertures sont copiées dans `data/covers/` lors du chargement ou de l'actualisation d'une série (repli sur l'adresse distante si la copie échoue). La visionneuse lit les livres CBZ (défilement ou page par page, sens manga détecté, signets de chapitres), les PDF (lecteur du navigateur) et les images enregistrées. L'**aperçu** d'un chapitre non téléchargé est disponible pour Mangas Origines uniquement ; pour EpsilonSoft, seul le lien vers la source est proposé. Les adresses de chapitres sont enregistrées à l'actualisation : actualisez une série ancienne pour obtenir les liens.
