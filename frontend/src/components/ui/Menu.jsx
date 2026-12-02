import { useEffect, useId, useRef, useState } from 'preact/hooks';
import { Button } from './Button.jsx';
import { Icon } from './Icon.jsx';
import './Menu.css';

/**
 * Menu déroulant accessible : un bouton ouvre une liste d’actions ; Échap, un clic ailleurs ou le choix d’une action le ferment.
 * items : [{ label, onSelect, checked?, count?, icon?, danger? }] ; `{ separator: true }` trace un trait, `{ heading }` un intitulé de groupe, `toggle` fait d’une entrée `checked` une case à cocher.
 * Quand `checked` est défini (vrai ou faux), l’entrée est un choix exclusif (radio) ; sinon c’est une action.
 */
export function Menu({ label, icon, items, align = 'end', variant = 'secondary', size = 'md', iconOnly, title, children }) {
  const [open, setOpen] = useState(false), ref = useRef(null), id = useId();
  useEffect(() => {
    if (!open) return;
    const away = e => { if (!ref.current?.contains(e.target)) setOpen(false); };
    const esc = e => { if (e.key === 'Escape') { setOpen(false); ref.current?.querySelector('button')?.focus(); } };
    document.addEventListener('pointerdown', away); document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('pointerdown', away); document.removeEventListener('keydown', esc); };
  }, [open]);
  return (
    <div class="menu" ref={ref}>
      <Button variant={variant} size={size} icon={icon} iconOnly={iconOnly} title={title} aria-label={label} aria-haspopup="menu" aria-expanded={String(open)} aria-controls={id} onClick={() => setOpen(!open)}>
        {children}{!iconOnly && <Icon name="chevron" size={16} />}
      </Button>
      {open && (
        <div id={id} class={`menu__list menu__list--${align}`} role="menu">
          {items.map((it, i) => it.separator ? <hr key={i} class="menu__sep" /> : it.heading ? <p key={i} class="menu__heading">{it.heading}</p> : (
            <button key={it.label} type="button" class={'menu__item' + (it.danger ? ' menu__item--danger' : '')} role={it.checked === undefined ? 'menuitem' : it.toggle ? 'menuitemcheckbox' : 'menuitemradio'} aria-checked={it.checked === undefined ? undefined : String(it.checked)}
              onClick={() => { setOpen(false); it.onSelect(); }}>
              {it.icon && <Icon name={it.icon} size={16} />}
              <span>{it.label}</span>
              {it.count !== undefined && <small>{it.count}</small>}
              {it.checked && <Icon name="check" size={16} class="menu__check" />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
