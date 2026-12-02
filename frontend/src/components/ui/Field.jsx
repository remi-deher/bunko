import './Field.css';
import { cx } from '../../lib/util.js';

/** Champ de formulaire : étiquette, contrôle (enfant), aide. `inline` place l’étiquette à gauche. */
export function Field({ label, for: id, hint, hintId, inline, srLabel, children }) {
  return (
    <div class={'field' + (inline ? ' field--inline' : '')}>
      <label class={srLabel ? 'sr-only' : 'field__label'} for={id}>{label}</label>
      {children}
      {hint && <small class="field__hint" id={hintId}>{hint}</small>}
    </div>
  );
}

/** Groupe de choix avec sa légende et une aide facultative sous les choix. */
export function Fieldset({ legend, hint, children, class: cls }) {
  return (
    <fieldset class={cx('fieldset', cls)}>
      <legend>{legend}</legend>
      {children}
      {hint && <small class="field__hint">{hint}</small>}
    </fieldset>
  );
}

/** Champ texte stylé ; toutes les propriétés HTML sont transmises. size : sm | md */
export function Input({ size = 'md', class: cls, ...rest }) {
  return <input class={cx(`input input--${size}`, cls)} {...rest} />;
}

/** Liste déroulante stylée. options : [{ value, label }] ou enfants <option>. */
export function Select({ size = 'md', options, class: cls, children, ...rest }) {
  return (
    <select class={cx(`input input--${size} select`, cls)} {...rest}>
      {options ? options.map(o => <option key={o.value} value={o.value}>{o.label}</option>) : children}
    </select>
  );
}

/** Case à cocher avec son libellé (cliquable sur toute la ligne). */
export function Checkbox({ label, class: cls, ...rest }) {
  return <label class={cx('check', cls)}><input type="checkbox" {...rest} /><span>{label}</span></label>;
}
