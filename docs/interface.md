# Interface

Organisation de l'interface web (`frontend/`) : échelle de valeurs, composants réutilisables et ajout d'une page. L'interface est écrite avec [Preact](https://preactjs.com/) et construite par [Vite](https://vite.dev/).

## Principes

- **Une seule échelle de valeurs.** Marges, espacements, rayons, tailles de texte et hauteurs de contrôles viennent de `src/styles/tokens.css`. Un composant n'écrit pas de valeur en pixels quand une variable existe ; `tests/js/styles.test.mjs` refuse toute marge, tout `padding` et tout `gap` hors de l'échelle `--space-*` (sauf `0`, `1px` et `2px`).
- **Un composant, une responsabilité, un fichier CSS.** Chaque composant importe sa propre feuille de style, préfixée par son nom (`.btn`, `.panel`, `.media-card`…). Aucune règle globale ne cible un élément d'une page précise.
- **Les pages assemblent, elles ne stylent pas.** Une fonctionnalité utilise d'abord les composants de base et la mise en page commune ; son CSS ne décrit que ce qui lui est propre.
- **La mise en page règle l'espacement entre blocs.** `Page` place un espacement unique (`--section-gap`) entre l'en-tête et chaque bloc ; `Section` fait de même entre son titre et son contenu. Les blocs n'ajoutent pas de marge extérieure.

## Échelle de valeurs

| Famille | Variables | Valeurs |
| --- | --- | --- |
| Espacements | `--space-1` à `--space-10` | 4, 8, 12, 16, 20, 24, 32, 40, 48, 64 px |
| Rayons | `--radius-sm`, `-md`, `-lg`, `-xl`, `-pill` | 8, 12, 16, 24 px, arrondi complet |
| Texte | `--text-xs` à `--text-2xl`, `--text-3xl`, `--text-hero` | 12 à 28 px, puis tailles fluides |
| Contrôles | `--control-sm`, `-md`, `-lg` | 36, 44, 52 px de hauteur minimale |
| Couleurs | `--bg`, `--surface`, `--text`, `--muted`, `--primary`, `--secondary`, états `--ok`, `--info`, `--warn`, `--err`… | Thème clair et sombre |

Le thème sombre redéfinit les mêmes variables de couleur, soit sur choix explicite (`data-theme="dark"`), soit en suivant le système en mode « auto ».

## Composants de base

Tous s'importent depuis `src/components/ui/index.js`.

| Composant | Rôle |
| --- | --- |
| `Button` | Bouton ou lien d'aspect bouton (`href`). Variantes `primary`, `secondary`, `ghost`, `accent`, `outline-dark` ; tailles `sm`, `md`, `lg` ; `icon`, `iconOnly`, `block`. |
| `Icon` | Icônes en trait, décoratives par défaut. |
| `Panel` | Surface encadrée (`padding` : `md` ou `lg`). |
| `MediaCard` | Carte « couverture et contenu » : résultat de recherche, reprise de lecture, tâche en cours (`tone="dark"`) ou en file (`density="compact"`). |
| `Cover` | Couverture d'une série, avec l'initiale du titre à défaut d'image. |
| `EmptyState` | État vide, toujours sur toute la largeur, y compris dans une grille. |
| `Alert`, `StatusText` | Message mis en avant (`error`, `warning`, `info`, `fresh`) ; texte d'état discret annoncé aux lecteurs d'écran. |
| `FilterChips` | Filtres exclusifs avec compteurs. |
| `Segmented`, `OptionList` | Choix exclusif compact (boutons ou boutons radio de formulaire) ; liste d'options radio. |
| `StatGrid` | Chiffres clés (tuiles ou variante sur fond sombre). |
| `ProgressBar` | Progression accessible, y compris inconnue. |
| `StatusBadge`, `Tag`, `TagList` | État d'un chapitre ou d'une tâche ; étiquettes d'information. |
| `Field`, `Input`, `Select`, `Checkbox`, `SearchField` | Champs de formulaire. |
| `PasswordField` | Mot de passe avec bouton afficher/masquer, jauge de robustesse facultative et message d'erreur lié au champ. |
| `Steps` | Indicateur d'étapes d'un assistant. |
| `Dialog`, `ask()` | Fenêtre modale native ; confirmation appelée comme une fonction (`await ask({ title, text })`). |
| `Rail` | Rangée d'éléments qui défile horizontalement (volumes d'une série, reprise de lecture). Les enfants directs sont les éléments, de largeur `itemWidth` ; « Afficher tout » (visible seulement si la rangée déborde) la déploie en grille, `expandable={false}` retire le bouton. Focalisable et annoncée comme un groupe. |
| `ListToolbar` | Barre d'outils d'une liste, collée en haut : recherche, tri (menu à icône sur mobile), affichage, filtres à compteurs qui défilent sans barre de défilement. |
| `Menu` | Menu déroulant accessible : actions ou choix exclusifs (`checked`), fermé par Échap ou un clic ailleurs. |
| `StatusStrip` | Bandeau d'état d'une ligne (tons `ok`, `info`, `warning`) avec actions discrètes : suivi automatique, suggestion de fusion. |
| `SettingsGroup` / `SettingRow` | Groupe de réglages en carte, et ligne de réglage (titre + explication à gauche, contrôle à droite, contenu déplié dessous) : page Paramètres. |
| `Stack`, `Cluster`, `Grid` | Primitives de mise en page : pile verticale, ligne avec retour, grille adaptative. |

La mise en page commune est dans `src/components/layout/` : `AppShell` (barre latérale repliable en rail d'icônes, rail permanent sur tablette, onglets en bas sur mobile ; barre haute `Topbar` avec fil d'Ariane, recherche globale, téléchargements en cours et menu du compte ; zone de contenu alignée en haut), `Page` (surtitre, titre, description, actions), `Section`, et `AuthLayout` pour les écrans hors application (connexion, assistant de premier lancement).

## Ajouter une page

1. Créer un dossier `src/features/<nom>/` avec un composant `<Nom>Page.jsx` qui retourne une `Page`.
2. Découper le contenu en `Section` et en composants de base ; ne créer un composant propre à la fonctionnalité que pour ce qui n'existe pas déjà.
3. Ajouter la route dans `src/state/router.js` (`ROUTES`) et dans `src/App.jsx`, puis le lien dans `LINKS` de `src/components/layout/Sidebar.jsx`.
4. Mettre l'état partagé dans un module de signaux du dossier (voir `features/jobs/jobs.js`) et la logique pure dans un fichier sans dépendance, testable par `node --test`.

## Commandes

```bash
cd frontend
npm ci            # dépendances
npm run dev       # développement, /api relayé vers http://127.0.0.1:8000
npm run build     # construction dans frontend/dist/
```
