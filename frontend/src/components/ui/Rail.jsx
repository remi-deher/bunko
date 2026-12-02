import { useEffect, useId, useRef, useState } from 'preact/hooks';
import { Button } from './Button.jsx';
import './Rail.css';
import { cx } from '../../lib/util.js';

// Dégradé sur le bord où il reste des éléments à découvrir (à la place de la barre de défilement).
function fade(el) {
  const max = el.scrollWidth - el.clientWidth;
  el.dataset.fadeStart = el.scrollLeft > 4 ? '1' : '';
  el.dataset.fadeEnd = max - el.scrollLeft > 4 ? '1' : '';
}

/**
 * Rangée d'éléments qui défile horizontalement. « Afficher tout » la déploie en grille qui passe à la ligne ;
 * le bouton n'apparaît que si la rangée déborde. Les enfants directs sont les éléments : ils prennent la largeur
 * `itemWidth` (CSS, 320px par défaut). `expandable={false}` donne un rail sans bouton.
 * Au clavier : le rail replié se fait défiler avec les flèches (il est focalisable), et le bouton annonce son état.
 */
export function Rail({ label, children, itemWidth, expandable = true, expandLabel = 'Afficher tout', collapseLabel = 'Réduire', class: cls }) {
  const [expanded, setExpanded] = useState(false), [overflow, setOverflow] = useState(false);
  const ref = useRef(null), id = useId();
  const count = Array.isArray(children) ? children.length : children ? 1 : 0;

  useEffect(() => {
    const el = ref.current;
    if (!el || !expandable) return;
    const measure = () => { if (!expanded) setOverflow(el.scrollWidth > el.clientWidth + 1); fade(el); };
    measure();
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [count, expanded, expandable]);

  return (
    <div class={cx('rail-wrap', cls)}>
      <div ref={ref} id={id} class={'rail' + (expanded ? ' rail--open' : '')} role="group" aria-label={label}
        tabIndex={expanded ? undefined : 0} onScroll={e => fade(e.currentTarget)} style={itemWidth ? { '--rail-item-w': itemWidth } : undefined}>
        {children}
      </div>
      {expandable && (overflow || expanded) && (
        <Button variant="secondary" size="sm" class="rail__toggle" aria-expanded={String(expanded)} aria-controls={id} onClick={() => setExpanded(!expanded)}>
          {expanded ? collapseLabel : expandLabel}
        </Button>
      )}
    </div>
  );
}
