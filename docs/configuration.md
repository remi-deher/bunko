# Configuration

Variables d'environnement (image Docker, ou ligne de commande pour une installation depuis les sources). Côté Python, chacune est déclarée avec sa valeur par défaut dans `src/bunko/config.py` (`ENVIRONMENT`) ; un test vérifie qu'elle figure dans ce tableau.

| Variable | Rôle | Défaut |
| --- | --- | --- |
| `PUID`, `PGID` | image Docker : utilisateur propriétaire des fichiers écrits (le conteneur démarre en root puis abandonne ses droits) | `568` |
| `BUNKO_CHOWN_LIBRARY=1` | image Docker : applique `PUID:PGID` à `/library` au démarrage (récursif) ; sinon seuls `/data` (tout fichier qui n'appartient pas à `PUID:PGID`, profil du navigateur compris) et le dossier personnel sont modifiés, et le démarrage échoue avec un message clair si `/library` n'est pas inscriptible | `0` |
| `BUNKO_PASSWORD` / `BUNKO_PASSWORD_FILE` | impose le mot de passe de l'interface (8 caractères minimum) ; il ne se change alors pas depuis l'interface | aucun : choisi dans l'assistant de premier lancement, puis modifiable dans Paramètres › Sécurité (voir ci-dessous) |
| `BUNKO_SECRET` | clé de signature des sessions ; la changer déconnecte tous les appareils | générée une fois dans `<données>/.session-secret` |
| `BUNKO_AUTH=off` | désactive l'authentification (réseau de confiance uniquement) | actif |
| `BUNKO_COOKIE_SECURE` | `1` derrière HTTPS, `0` sinon | `auto` (suit `X-Forwarded-Proto`) |
| `BUNKO_SESSION_DAYS` | durée d'une session | `30` |
| `FORWARDED_ALLOW_IPS` | proxys de confiance pour `X-Forwarded-For` d'Uvicorn (`BUNKO_TRUST_PROXY=1` active en outre la lecture directe de `X-Forwarded-For` par la limitation d'essais) | `127.0.0.1` |
| `BUNKO_HOST`, `BUNKO_PORT` | adresse et port d'écoute de `python -m bunko` (installation depuis les sources ; l'image Docker écoute sur `0.0.0.0:8000`) | `127.0.0.1` et `8000` |
| `BUNKO_WEB_DIR` | dossier de l'interface construite à servir | `frontend/dist` |
| `BUNKO_SEARCH_IDLE` | secondes d'inactivité avant fermeture du navigateur de recherche | `600` |
| `BUNKO_JOB_IDLE_TIMEOUT` | secondes sans sortie d'une tâche de téléchargement avant arrêt forcé | `600` |
| `MANGA_DATA` / `MANGA_LIBRARY_DIR` | dossiers de données et de bibliothèque | `./data` et `./library` (`/data` et `/library` en Docker) |
| `BUNKO_LIBRARY_ROOTS` | dossiers (séparés par `:`) dans lesquels l'explorateur peut naviguer et où une bibliothèque peut être créée. Par défaut, la racine du système de fichiers (en Docker, celle du conteneur : on y choisit parmi les dossiers montés, comme dans Radarr ou Sonarr) ; les dossiers système (`/etc`, `/usr`, `/proc`…) restent masqués. Restreignez-la pour limiter ce qui est proposé (voir [Bibliothèques](bibliotheques.md)) | `/` |
| `MANGA_IMAGES_DIR_<SLUG>` / `MANGA_BOOKS_DIR_<SLUG>` | dossier particulier pour une série Mangas Origines ; `<SLUG>` est le nom de la série en majuscules, tirets remplacés par des soulignés (ex. `MANGA_IMAGES_DIR_MA_SERIE`) | `<bibliothèque>/<slug>/{images,livres}` |
| `BUNKO_CHROME`, `BUNKO_CHROME_ARGS` | chemin du navigateur et arguments supplémentaires | détection automatique |
| `BUNKO_SOFTWARE_GL` | `1` émule WebGL par SwiftShader, `0` utilise le GPU. Sans variable : SwiftShader seulement s'il n'y a pas de `/dev/dri`. EpsilonSoft refuse de charger ses résultats sans WebGL | automatique |
| `BUNKO_CAPTURE_HEIGHT` | hauteur de la fenêtre (en pixels, 600 à 16000) pendant la capture des planches d'EpsilonSoft (aperçu et téléchargement). Une fenêtre plus haute demande moins de pas de défilement, donc moins de temps ; vérifiez l'ordre des planches dans un livre créé avec ce réglage. Chaque capture inscrit sa durée, son nombre de pas et la hauteur utilisée dans le journal du conteneur (aperçu) ou dans les détails de la tâche (téléchargement) | hauteur de l'écran |
| `BUNKO_BROWSER_PROFILE` | racine des profils Chrome, un dossier par source (cookie Cloudflare `cf_clearance` propre à chaque site) ; `off` la désactive. Deux navigateurs de la même source ne partagent pas le dossier : le second prend un profil temporaire. Un profil que Bunko ne peut pas écrire, ou avec lequel Chrome ne démarre pas (« Failed to connect to Chrome URL »), est remplacé par un profil temporaire, avec un avertissement dans le journal ; la vérification Cloudflare est alors refaite à chaque démarrage du navigateur | `<données>/browser-profile/<source>` |
| `MANGA_BOTA_VENV` | environnement Python contenant Botasaurus, s'il est séparé | aucun |

### Mot de passe

Sans `BUNKO_PASSWORD`, le premier lancement ouvre un **assistant** : toute page mène à `/setup.html`, où l'on choisit le mot de passe. La **première personne** qui termine l'assistant le définit ; ensuite l'assistant est fermé et seule la connexion reste possible. Terminez donc cette étape avant d'exposer le port, ou fixez `BUNKO_PASSWORD`.

Le mot de passe se change ensuite dans **Paramètres › Sécurité** (le mot de passe actuel est demandé). Le changer déconnecte tous les autres appareils ; la session en cours est conservée. Seule une empreinte scrypt est enregistrée, dans `data/.password-hash` (`/data/.password-hash` en Docker, droits `0600`).

Mot de passe oublié : arrêtez Bunko, supprimez `data/.password-hash`, puis redémarrez : l'assistant s'ouvre de nouveau.

Les versions précédentes généraient un mot de passe conservé en clair dans `data/.password`. Ce fichier est supprimé au démarrage et l'assistant s'ouvre pour en choisir un nouveau (sauf si `BUNKO_PASSWORD` est défini).

Le conteneur démarré avec `user:` ou `--user` n'est pas root : `PUID`/`PGID` sont alors ignorés et les dossiers montés doivent déjà lui appartenir.

### Variantes de l'image

| Variante | Contenu | Taille | Sources |
| --- | --- | --- | --- |
| complète (`latest`, `x.y.z`) | Google Chrome + Weston | ~1,8 Go | Mangas Origines et EpsilonSoft |
| `slim` (`slim`, `x.y.z-slim`) | sans navigateur | ~250 Mo | Mangas Origines seulement |

Google Chrome est le même navigateur qu'une session de bureau. L'image de base est figée par empreinte et mise à jour par Dependabot. Le bac à sable de Chrome exige `seccomp: unconfined` dans Compose. Si l'hôte a de l'IPv6, ajoutez aussi `sysctls: net.ipv6.conf.all.disable_ipv6: "1"` : le navigateur sort alors en IPv4, comme un poste de bureau, et Cloudflare ne rejoue pas son défi (en IPv6 la recherche EpsilonSoft échouait).

### Authentification

Un mot de passe unique, vérifié à `/api/auth/login`, donne un cookie de session signé (`HttpOnly`, `SameSite=Lax`, `Secure` sous HTTPS). Toute l'API et l'interface en dépendent, sauf `/healthz` et la page de connexion. Cinq échecs en cinq minutes depuis une même adresse bloquent les essais suivants (429). Changer le mot de passe ferme toutes les sessions. L'interface n'est pas faite pour être exposée telle quelle sur Internet : placez-la derrière un proxy HTTPS (et réglez `BUNKO_COOKIE_SECURE` et `FORWARDED_ALLOW_IPS`).

## Reprendre le suivi d'anciens scripts

Le suivi des chapitres téléchargés est enregistré dans la base SQLite de Bunko. Si vous venez d'anciens scripts de téléchargement qui tenaient un fichier JSON (`{série: {url, completed, books}}`), importez-le une fois :

```bash
bunko import-legacy chemin/vers/ancien-suivi.json
```

L'import ajoute les séries et les chapitres manquants sans rien écraser. Dans Docker : `docker compose exec bunko python -m bunko import-legacy /data/ancien-suivi.json` (après avoir déposé le fichier dans le dossier de données).
