import { useEffect, useId, useRef } from 'preact/hooks';
import './Dialog.css';

/**
 * Fenêtre modale native (<dialog>) : piège du focus, touche Échap et fond gérés par le navigateur.
 * open : affichée ou non ; onClose : appelée à chaque fermeture (bouton, Échap) ; size : sm | md | lg.
 * footer : boutons d’action, alignés à droite.
 */
export function Dialog({ open, onClose, title, size = 'md', footer, children, as: Tag = 'div', onSubmit }) {
  const ref = useRef(null), id = useId();
  useEffect(() => {
    const d = ref.current;
    if (open && !d.open) d.showModal();
    else if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} class={`dialog dialog--${size}`} aria-labelledby={id} onClose={() => onClose && onClose()}>
      {open && (
        <Tag class="dialog__inner" onSubmit={onSubmit}>
          <h2 id={id} class="dialog__title">{title}</h2>
          <div class="dialog__body">{children}</div>
          {footer && <div class="dialog__footer">{footer}</div>}
        </Tag>
      )}
    </dialog>
  );
}
