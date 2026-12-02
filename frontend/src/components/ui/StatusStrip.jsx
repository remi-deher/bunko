import './StatusStrip.css';

/**
 * Bandeau d’état sur une ligne : un texte (avec un point de couleur) et, à droite, des actions discrètes.
 * tone : ok (par défaut) | info | warning.
 */
export function StatusStrip({ tone = 'ok', role, children, actions }) {
  return (
    <div class={`status-strip status-strip--${tone}`} role={role}>
      <span class="status-strip__dot" aria-hidden="true" />
      <p class="status-strip__text">{children}</p>
      {actions && <div class="status-strip__actions">{actions}</div>}
    </div>
  );
}
