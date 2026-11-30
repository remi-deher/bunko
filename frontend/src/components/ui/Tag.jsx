import './Tag.css';

// Étiquette d’information (source, bibliothèque, suivi). tone : neutral | ok | dark | outline
export function Tag({ tone = 'neutral', title, children }) {
  return <span class={`tag tag--${tone}`} title={title}>{children}</span>;
}

// Rangée d’étiquettes qui passe à la ligne.
export function TagList({ children }) {
  return <div class="tag-list">{children}</div>;
}
