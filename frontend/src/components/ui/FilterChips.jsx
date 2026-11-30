import './FilterChips.css';

/**
 * Groupe de filtres exclusifs, avec un compteur par filtre.
 * options : [{ key, label, count }] ; value : clé active ; onChange(clé).
 */
export function FilterChips({ label, options, value, onChange }) {
  return (
    <div class="chips" role="group" aria-label={label}>
      {options.map(o => (
        <button key={o.key} type="button" class="chip" aria-pressed={String(value === o.key)} onClick={() => onChange(o.key)}>
          {o.label}{o.count !== undefined && <em class="chip__count">{o.count}</em>}
        </button>
      ))}
    </div>
  );
}
