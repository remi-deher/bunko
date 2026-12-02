import { useState } from 'preact/hooks';
import { passwordStrength, STRENGTH_LABEL } from '../../lib/password.js';
import { Icon } from './Icon.jsx';
import './Field.css';
import './PasswordField.css';

/**
 * Champ mot de passe avec étiquette et bouton « Afficher / Masquer ».
 * strength : affiche une jauge de robustesse (nouveau mot de passe) ; hint : aide sous le champ ; error : message lié au champ.
 */
export function PasswordField({ id, label, value, onInput, autocomplete = 'current-password', strength, hint, error, inputRef, ...rest }) {
  const [shown, setShown] = useState(false);
  const level = strength ? passwordStrength(value) : 0;
  const describedBy = [hint && id + '-hint', error && id + '-error'].filter(Boolean).join(' ') || undefined;
  return (
    <div class="pwd">
      <label class="field__label" for={id}>{label}</label>
      <div class="pwd__control">
        <input ref={inputRef} id={id} class="input pwd__input" type={shown ? 'text' : 'password'} value={value} autocomplete={autocomplete}
          spellcheck={false} autocapitalize="off" aria-invalid={error ? 'true' : undefined} aria-describedby={describedBy}
          onInput={e => onInput(e.currentTarget.value)} {...rest} />
        <button type="button" class="pwd__toggle" aria-pressed={String(shown)} aria-label={shown ? 'Masquer le mot de passe' : 'Afficher le mot de passe'}
          onClick={() => setShown(s => !s)}>
          <Icon name={shown ? 'eye-off' : 'eye'} />
        </button>
      </div>
      {strength && value && (
        <div class={`pwd__meter pwd__meter--${level}`} aria-live="polite">
          <span class="pwd__bars" aria-hidden="true"><i /><i /><i /></span>
          <span>Robustesse : {STRENGTH_LABEL[level]}</span>
        </div>
      )}
      {hint && <small class="field__hint" id={id + '-hint'}>{hint}</small>}
      {error && <small class="pwd__error" id={id + '-error'}>{error}</small>}
    </div>
  );
}
