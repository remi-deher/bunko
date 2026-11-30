import { Cover } from './Cover.jsx';
import './MediaCard.css';

/**
 * Carte « couverture à gauche, contenu à droite », commune à la recherche, la reprise de lecture et aux tâches.
 * - cover : { title, src } ; coverSize : xs | sm | md | lg (taille de Cover) ; leading : élément avant la couverture.
 * - title / href : titre (lien facultatif, toute la carte devient cliquable) ; titleTag : h2 | h3.
 * - eyebrow : ligne au-dessus du titre ; tags : étiquettes sous le titre ; aside : élément aligné à droite du titre.
 * - children : texte ; actions : boutons en bas.
 * - tone : surface | dark (dégradé sombre) ; highlight : bordure accentuée ; density : normal | compact.
 */
export function MediaCard({ cover, coverSize = 'md', leading, title, href, titleTag: H = 'h3', eyebrow, tags, aside, children, actions, tone = 'surface', highlight, density = 'normal', class: cls, style }) {
  const className = ['media-card', `media-card--${tone}`, `media-card--${density}`, highlight && 'media-card--highlight', href && 'media-card--link', cls].filter(Boolean).join(' ');
  return (
    <article class={className} style={style}>
      {leading}
      {cover && <Cover title={cover.title} src={cover.src} size={coverSize} />}
      <div class="media-card__body">
        <div class="media-card__head">
          <div class="media-card__titles">
            {eyebrow}
            <H class="media-card__title">{href ? <a href={href}>{title}</a> : title}</H>
            {tags}
          </div>
          {aside}
        </div>
        {children}
        {actions && <div class="media-card__actions">{actions}</div>}
      </div>
    </article>
  );
}
