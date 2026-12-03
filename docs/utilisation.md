# Utilisation

Le parcours de l'interface, la recherche et la lecture.

## Parcours

Découvrir (recherche sur les deux sources, avec l'état de chaque source) → fiche série (couverture, chapitres, filtre, plage « 1-20 », « Nouveaux chapitres », résumé des choix) → Téléchargements (en cours et file d’attente, puis historique regroupé par série — la plus récemment téléchargée d’abord, chaque série se déplie, « Afficher plus » pour la suite ; Annuler / Reprendre / Réessayer, détails techniques) → Livres créés (sur la fiche et dans la bibliothèque).

L'état d'un chapitre n'est « Téléchargé » que si le suivi enregistré le confirme **et** que le fichier existe ; un fichier seul est signalé « À vérifier ». Deux colonnes sont ajoutées automatiquement à SQLite au premier lancement (`series.cover`, `jobs.progress`), sans toucher aux données existantes.

## Premier lancement et paramètres

Au premier accès, un assistant fait choisir le mot de passe de l'interface (sauf si `BUNKO_PASSWORD` est défini). La page **Paramètres** regroupe ensuite la section **Sécurité** (changer le mot de passe, se déconnecter) et l'**Affichage** (thème automatique, clair ou sombre). Détails : [Configuration](configuration.md#mot-de-passe).

## Bibliothèques

Les séries peuvent être rangées dans plusieurs dossiers, chacun correspondant à une bibliothèque : voir [Bibliothèques](bibliotheques.md).

## Recherche

L’interface interroge chaque source séparément (`GET /api/search/mangas-origines`, `GET /api/search/epsilonsoft` et `GET /api/search/mangadex` et `GET /api/search/sushiscan`) et affiche les résultats dès leur arrivée. Mangas Origines utilise une requête HTTP. Pour EpsilonSoft, Bunko ouvre la bibliothèque dans le navigateur et reprend les correspondances du site par titre, auteur ou artiste. Par exemple, chercher « Da Wul » permet de trouver *Dungeon Reset*. Si Cloudflare refuse l’accès ou si les résultats ne se chargent pas à temps, la colonne EpsilonSoft affiche une erreur. MangaDex passe par son API officielle : seules les séries qui ont encore des chapitres français hébergés par le site sont proposées, et les chapitres à lien externe ou planifiés sont ignorés.

À l’ouverture de « Découvrir », `POST /api/search/warmup` prépare le navigateur en arrière-plan. Le processus garde la session ouverte entre les recherches et se ferme après 10 minutes d’inactivité (`BUNKO_SEARCH_IDLE`, en secondes). Bunko conserve les recherches réussies en mémoire pendant 5 minutes. Relancer la même requête depuis l’interface les rafraîchit.

### Volumes

Certaines séries ne sont publiées qu'en **volumes** (tomes entiers), parfois à côté de chapitres : c'est le cas de la plupart des séries de Sushi-Scan et de quelques-unes de Mangas Origines. Sur la fiche, les volumes sont séparés des chapitres : une section **Volumes** en premier (s'il y en a), sous forme de rail de tuiles qui défile horizontalement, puis la section **Chapitres** en liste. Le bouton « Afficher tout » (visible quand le rail déborde) déploie les volumes en grille ; « Réduire » le replie. Un volume se sélectionne, se télécharge et se lit comme un chapitre : un fichier `volume-003.cbz` par volume, un livre par entrée avec l'option « Un fichier par chapitre ».

Chaque section a ses propres boutons « Tout », « Nouveaux » et « Aucun », qui n'agissent que sur elle : un volume contient des chapitres, et tout cocher dans les deux télécharge le contenu en double. La plage (« 1-20 ») ne porte que sur les chapitres. Les filtres par état et par numéro valent pour les deux sections. Le même volume exposé par deux sources se regroupe comme un chapitre.

En interne, le volume 3 est rangé parmi les chapitres de sa série sous le numéro 10003 (`VOLUME_BASE + 3`, voir [Ajouter une source](sources.md#volumes)) ; c'est ce numéro qu'on retrouve dans l'API (`chapters`, `states`, `books[].chapters`). Pour une source qui expose des volumes, un chapitre numéroté 10000 ou plus serait donc ignoré.

### Recréer un livre

Un livre de chapitre dont le CBZ n'a qu'une seule planche est signalé sur la fiche (« Une seule page : chapitre probablement incomplet »), avec un bouton « Recréer » par livre et un bouton « Recréer ces N livres ». Cela concerne surtout les chapitres téléchargés avant la version 1.4.2 depuis Mangas Origines, en lecture « page par page ». Un chapitre vraiment très court reste possible : vérifiez-le avant de le recréer.

« Recréer » lance une tâche normale avec l'option `replace` (`POST /api/jobs`, série seule, pas un groupe) : le téléchargeur reçoit `--remplacer`, reprend les planches déjà enregistrées, retélécharge les manquantes et remplace le livre existant, dans le même format que l'ancien. Le sens de lecture est celui de votre dernier téléchargement de la série. Sans cette option, un livre déjà présent est toujours conservé.

## Métadonnées (ComicInfo.xml)

Chaque CBZ créé contient un `ComicInfo.xml` : série, numéro de chapitre ou de volume, titre, langue (`fr`), sens de lecture, nombre de pages et signets. Dans le menu **Plus** d'une fiche, **Métadonnées (ComicInfo)…** permet de les retoucher (sur une série rassemblée, une entrée par source) :

- **Série** : titre, auteur, dessinateur, éditeur, genres, langue, résumé et sens de lecture, repris dans tous ses livres.
- **Livre** : titre, numéro, année, auteur et résumé d'un livre CBZ, prioritaires sur la série.
- **Aperçu XML** : le fichier obtenu, avant même d'enregistrer.

**Enregistrer** garde les retouches dans Bunko : elles servent aux livres créés ou recréés ensuite, sans modifier les fichiers présents. **Appliquer aux livres existants** réécrit après confirmation le `ComicInfo.xml` de chaque CBZ, sans retélécharger les images. Un champ vide garde la valeur automatique. Les PDF n'ont pas de métadonnées. Komga et Kavita voient les changements après une nouvelle analyse ou une actualisation des métadonnées.

## Réglages de lecture

Dans la visionneuse, le bouton **Affichage** ouvre un tiroir posé au-dessus des planches ; un clic sur la page le referme.

- **Affichage** : Auto (deux pages sur un écran large en paysage, sinon une), 1 page, 2 pages ou Vertical.
- **Sens** : vers la droite ou vers la gauche. Sans choix de votre part, il suit le livre.
- **Ajuster** : Écran, Largeur, Hauteur ou taille Réelle.
- **Couverture seule** (Auto et 2 pages) : la première page reste seule. Une planche plus large que haute s'affiche toujours seule.
- **Par défaut** : « Cette série » enregistre le réglage pour la série (toutes les sources d'une série rassemblée) ; « Toutes » en fait le réglage général et retire celui de la série. Les autres séries qui ont leur propre réglage le gardent. Sans enregistrement, un changement ne dure que jusqu'à la fermeture de la visionneuse.

**Masquer les barres automatiquement** (réglage commun à toutes les séries, enregistré dès qu'il est coché) : les barres du haut et du bas partent après quelques secondes. La souris en haut ou en bas de l'écran, ou un clic ou un toucher au centre, les fait réapparaître ; un balayage ou un changement de page ne le fait pas. Elles restent tant que le tiroir ou un menu est ouvert.

Après la dernière page, « Chapitre terminé » propose le suivant. Le réglage général se change aussi dans **Paramètres**. Les PDF gardent le lecteur du navigateur.

## Couvertures et visionneuse

Les couvertures sont copiées dans `data/covers/` lors du chargement ou de l'actualisation d'une série (repli sur l'adresse distante si la copie échoue). Une couverture distante (résultats de recherche, repli ci-dessus) est affichée par le serveur, `GET /api/cover/<clé>` : les sites refusent souvent qu'une page d'une autre origine, sans Referer, charge leurs images. La clé est donnée par le serveur avec les résultats et les fiches (`covers.proxy_url`) : le serveur ne télécharge que des couvertures qu'une source lui a elle-même fournies, jamais une adresse choisie par la requête. Il la récupère avec les en-têtes que la source impose et en garde une miniature 14 jours dans `data/cover-cache/` (600 copies au plus, servies même après un redémarrage). Une couverture qui vient d'échouer n'est pas redemandée pendant 5 minutes. Pour EpsilonSoft, Cloudflare refuse le serveur : ses couvertures sont lues par le navigateur persistant de la source (celui de la recherche), une par une, ce qui prend environ 0,1 s chacune une fois le navigateur chaud ; la première requête après une période d'inactivité peut attendre son démarrage. La visionneuse lit les livres CBZ (défilement ou page par page, sens manga détecté, signets de chapitres), les PDF (lecteur du navigateur) et les images enregistrées. L'**aperçu** d'un chapitre non téléchargé est disponible pour Mangas Origines uniquement ; pour EpsilonSoft, seul le lien vers la source est proposé. Les adresses de chapitres sont enregistrées à l'actualisation : actualisez une série ancienne pour obtenir les liens.
