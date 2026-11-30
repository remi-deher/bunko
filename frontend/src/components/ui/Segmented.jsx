import { Icon } from './Icon.jsx';
import './Segmented.css';

/**
 * Choix exclusif compact.
 * - Boutons (par défaut) : options [{ value, label, icon, title }], value, onChange(value).
 * - Boutons radio de formulaire (`name` fourni) : mêmes options, une colonne par option.
 * tone : light (par défaut) | dark (sur fond sombre).
 */
export function Segmented({ label, options, value, onChange, name, tone = 'light', iconOnly }) {
  if (name) {
    return (
      <div class="seg seg--fill" style={{ '--seg-cols': options.length }}>
        {options.map(o => (
          <label key={o.value} class="seg__item" title={o.title}>
            <input type="radio" name={name} value={o.value} checked={value === o.value} onChange={() => onChange(o.value)} />
            {o.label}
          </label>
        ))}
      </div>
    );
  }
  return (
    <div class={`seg seg--${tone}`} role="group" aria-label={label}>
      {options.map(o => (
        <button key={o.value} type="button" class={'seg__item' + (iconOnly ? ' seg__item--icon' : '')} aria-pressed={String(value === o.value)}
          title={o.title} aria-label={iconOnly ? o.label : undefined} onClick={() => onChange(o.value)}>
          {o.icon && <Icon name={o.icon} />}{!iconOnly && o.label}
        </button>
      ))}
    </div>
  );
}

// Liste d’options radio sur plusieurs lignes (choix plus longs à lire).
export function OptionList({ name, options, value, onChange }) {
  return (
    <div class="opts">
      {options.map(o => (
        <label key={o.value} class="opt">
          <input type="radio" name={name} value={o.value} checked={value === o.value} onChange={() => onChange(o.value)} />
          {o.label}
        </label>
      ))}
    </div>
  );
}
