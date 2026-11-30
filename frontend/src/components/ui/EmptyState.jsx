import { Button } from './Button.jsx';
import './EmptyState.css';

/**
 * État vide : toujours sur toute la largeur disponible (y compris dans une grille).
 * action : { label, href } ou { label, onClick }.
 */
export function EmptyState({ title, children, action }) {
  return (
    <div class="empty">
      <p class="empty__title">{title}</p>
      {children && <p class="empty__text">{children}</p>}
      {action && <Button variant="secondary" href={action.href} onClick={action.onClick}>{action.label}</Button>}
    </div>
  );
}
