import './Stat.css';

/**
 * Grille de chiffres clés. items : [{ value, label, tone }] ; tone : hot | bad.
 * variant : cards (tuiles, par défaut) | hero (sur fond sombre, ligne au-dessus).
 */
export function StatGrid({ items, variant = 'cards' }) {
  return (
    <dl class={`stats stats--${variant}`}>
      {items.map(s => (
        <div key={s.label} class={'stat' + (s.tone ? ` stat--${s.tone}` : '')}>
          <dt class="stat__label">{s.label}</dt>
          <dd class="stat__value">{s.value}</dd>
        </div>
      ))}
    </dl>
  );
}
