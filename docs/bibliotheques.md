# Bibliothèques

Ranger les séries dans plusieurs dossiers (par exemple mangas, bandes dessinées, ou un disque local et un NAS).

## Principe

Une bibliothèque est un nom associé à un dossier du serveur. Chaque série appartient à une seule bibliothèque et y écrit ses images et ses livres :

| Source | Dossier d'une série |
| --- | --- |
| Mangas Origines | `<dossier de la bibliothèque>/<série>/{images,livres}` |
| EpsilonSoft | `<dossier de la bibliothèque>/epsilonsoft/<série>/{images,livres}` |
| MangaDex | `<dossier de la bibliothèque>/mangadex/<identifiant MangaDex>/{images,livres}` |
| Sushi-Scan | `<dossier de la bibliothèque>/sushiscan/<série>/{images,livres}` |

Une bibliothèque par défaut, nommée « Bibliothèque », existe toujours. Son dossier est `MANGA_LIBRARY_DIR` (`./library` depuis les sources, `/library` dans Docker) ; il ne se change que par cette variable. Les séries déjà enregistrées y sont rattachées automatiquement à la mise à jour : rien ne change tant que vous n'ajoutez pas d'autre bibliothèque.

La base SQLite reste unique : le suivi, la progression de lecture et les groupes sont communs à toutes les bibliothèques.

## Rangement pour Komga ou Kavita

Chaque bibliothèque, y compris celle par défaut, a un **rangement** : « Bunko » (tableau ci-dessus) ou « Komga / Kavita ». Avec ce second choix :

```text
<dossier de la bibliothèque>/
└─ Solo Leveling/
   ├─ Solo Leveling - ch. 012.cbz
   └─ Solo Leveling - vol. 003.cbz
```

- Les images enregistrées vont dans les données de Bunko (`data/images/<source>/<série>`), pour que le lecteur externe ne les voie pas. Prévoyez la place sur ce disque, en particulier sous Docker.
- Le dossier porte le titre de la série. S'il est déjà pris, la source est ajoutée (« Solo Leveling [MangaDex] »), puis un numéro. Il ne change plus ensuite, même si le titre change.
- Le choix ne concerne que les **nouvelles** séries (ou une série sans fichier qui change de bibliothèque) : aucun fichier existant n'est déplacé.
- Retirer une série en conservant ses fichiers puis l'ajouter à nouveau crée un nouveau dossier.
- Les surcharges `MANGA_IMAGES_DIR_<SLUG>` et `MANGA_BOOKS_DIR_<SLUG>` restent prioritaires.

Les métadonnées de ces fichiers se règlent depuis la fiche : voir [Métadonnées](utilisation.md#métadonnées-comicinfoxml).

## Ajouter une bibliothèque

Dans la vue **Bibliothèque**, le bouton **Bibliothèques** ouvre la fenêtre de gestion.

1. Saisissez un nom.
2. Cliquez sur **Parcourir…** pour choisir le dossier (voir ci-dessous), ou saisissez directement son chemin.
3. Choisissez le rangement des fichiers.
4. Cliquez sur **Ajouter la bibliothèque**.

Le dossier est créé s'il n'existe pas. Il doit être inscriptible par l'utilisateur de Bunko, et ne peut servir qu'à une seule bibliothèque.

### L'explorateur de dossiers

Comme dans Radarr ou Sonarr, l'explorateur part de la racine du système de fichiers du serveur (en Docker, celle du conteneur) : on y retrouve les dossiers montés, et on choisit celui qui servira de bibliothèque. Il permet de remonter au dossier parent, de passer par le fil d'Ariane et de créer un nouveau dossier. **Choisir ce dossier** est désactivé tant que le dossier courant n'est pas inscriptible.

- Les dossiers système (`/etc`, `/usr`, `/proc`, `/var`…), les dossiers internes de Bunko (`/data`, `/app`), les dossiers cachés et les fichiers ne sont pas proposés ; les bibliothèques imbriquées (parent ou sous-dossier d'une autre) et les chemins qui sortent des racines (`..`, liens symboliques) sont refusés.
- La variable `BUNKO_LIBRARY_ROOTS` restreint les racines proposées (voir [Configuration](configuration.md)).

## Utiliser plusieurs bibliothèques

- Dès qu'il y a deux bibliothèques, la vue **Bibliothèque** affiche un sélecteur : **Toutes les bibliothèques** ou une seule. Le choix est mémorisé. Avec « Toutes », chaque série porte le nom de sa bibliothèque.
- Une série ajoutée pendant qu'une bibliothèque est affichée y est rangée. Avec « Toutes », elle va dans la bibliothèque par défaut.
- Sur la fiche d'une série, le nom de sa bibliothèque est affiché. **Changer de bibliothèque** n'est proposé que tant que la série n'a aucun livre : Bunko ne déplace jamais de fichiers.
- Une bibliothèque se renomme à tout moment. Elle ne se supprime que si elle ne contient plus de série, et la bibliothèque par défaut ne se supprime pas. Supprimer une bibliothèque la retire de la liste sans toucher au dossier ni à ses fichiers.

Les surcharges `MANGA_IMAGES_DIR_<SLUG>` et `MANGA_BOOKS_DIR_<SLUG>` restent prioritaires sur la bibliothèque d'une série.

## Docker

L'explorateur ne voit que ce qui est monté dans le conteneur. Pour utiliser un dossier de l'hôte :

1. montez-le dans `compose.yaml` (voir l'exemple commenté), puis redémarrez le conteneur ;
2. donnez à l'utilisateur `PUID:PGID` le droit d'y écrire ;
3. ajoutez la bibliothèque depuis l'interface.

```yaml
    volumes:
      - ./data:/data
      - ./library:/library          # bibliothèque par défaut
      - /mnt/disque2/bd:/bd         # autre bibliothèque : choisissez /bd dans l'explorateur
```

`BUNKO_CHOWN_LIBRARY=1` ne concerne que `/library` ; les droits des autres montages se règlent sur l'hôte. Si l'utilisateur ne peut pas écrire dans le dossier choisi, l'interface le signale à la création.

## Limites actuelles

- Les fichiers déjà présents dans le dossier d'une nouvelle bibliothèque ne sont pas détectés : seules les séries ajoutées dans Bunko y sont rangées.
- Une série ne change pas de bibliothèque une fois ses fichiers créés.
- Le dossier d'une bibliothèque ne change plus dès qu'elle contient des séries.

## API

| Route | Rôle |
| --- | --- |
| `GET /api/libraries` | liste, avec le nombre de séries |
| `POST /api/libraries` | création : `{name, path, layout}` (`bunko` par défaut, ou `lecteur`) |
| `PATCH /api/libraries/{id}` | renommage, rangement des nouvelles séries et, tant qu'elle est vide, changement de dossier |
| `DELETE /api/libraries/{id}` | suppression (refusée si non vide ou par défaut) |
| `GET /api/libraries/browse?path=` | sous-dossiers d'un dossier du serveur |
| `POST /api/libraries/browse/mkdir` | création d'un sous-dossier : `{parent, name}` |
| `PUT /api/series/library` | change la bibliothèque d'une série sans fichier : `{url, library_id}` |
| `DELETE /api/series?url=&delete_files=` | retire une série de la base (et ses fichiers si `delete_files=true`) |

`POST /api/series` et `POST /api/series/refresh` acceptent un `library_id` facultatif, appliqué seulement à une série nouvelle. Les fiches de série exposent `library_id`.
