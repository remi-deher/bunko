import { useRef } from 'preact/hooks';
import { Icon } from './Icon.jsx';
import './SearchField.css';

/**
 * Champ avec icône, bouton d’effacement facultatif et raccourci clavier affiché.
 * size : md | lg (grand champ de page) | xl (grand champ du héros) ; icon : search | link.
 */
export function SearchField({ id, label, icon = 'search', size = 'md', value, onInput, onClear, kbd, inputRef, ...rest }) {
  const localRef = useRef(null);
  const setRef = el => {
    localRef.current = el;
    if (typeof inputRef === 'function') inputRef(el);
    else if (inputRef) inputRef.current = el;
  };
  return (
    <div class={`search search--${size}`}>
      <label class="sr-only" for={id}>{label}</label>
      <Icon name={icon} size={size === 'xl' ? 22 : size === 'lg' ? 20 : 18} class="search__icon" />
      <input id={id} ref={setRef} class="search__input" value={value} onInput={e => onInput(e.currentTarget.value)} autocomplete="off" {...rest} />
      {onClear && value && (
        <button type="button" class="search__clear" aria-label="Effacer" onClick={() => { onClear(); localRef.current?.focus(); }}><Icon name="close" size={16} /></button>
      )}
      {kbd && !value && <kbd class="search__kbd" aria-hidden="true">{kbd}</kbd>}
    </div>
  );
}
