import './Alert.css';
import { cx } from '../../lib/util.js';

/** Message mis en avant. tone : error | warning | info | fresh. `action` s’affiche à droite. */
export function Alert({ tone = 'error', role, children, action }) {
  return (
    <div class={`alert alert--${tone}`} role={role ?? (tone === 'error' ? 'alert' : undefined)}>
      <div class="alert__body">{children}</div>
      {action && <div class="alert__action">{action}</div>}
    </div>
  );
}

/** Texte d’état discret (chargement, résultat d’une action). Annoncé poliment ; masqué quand il est vide. */
export function StatusText({ children, live = true, class: cls }) {
  return <p class={cx('status-text', cls)} role={live ? 'status' : undefined} hidden={!children}>{children}</p>;
}
