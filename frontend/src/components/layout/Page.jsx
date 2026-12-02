import { useEffect, useRef } from 'preact/hooks';
import { pageTitle } from '../../state/app.js';
import './Page.css';
import { cx } from '../../lib/util.js';

// Au premier affichage, le focus reste en haut de la page ; ensuite, il va au titre de chaque nouvelle page (lecteurs d’écran).
let firstPage = true;
export function useRouteFocus(ref, key, preserveScroll = false) {
  useEffect(() => {
    if (firstPage) { firstPage = false; return; }
    ref.current?.focus({ preventScroll: true });
    if (!preserveScroll) scrollTo(0, 0);
  }, [key]);
}

/**
 * Page : en-tête (surtitre, titre, description, actions à droite) puis contenu en sections espacées régulièrement.
 * docTitle : titre de l’onglet.
 */
export function Page({ eyebrow, title, description, actions, docTitle, preserveScroll = false, children }) {
  const h1 = useRef(null);
  useRouteFocus(h1, title, preserveScroll);
  useEffect(() => { if (docTitle) pageTitle.value = docTitle; }, [docTitle]);
  return (
    <div class="page">
      <header class="page-header">
        <div class="page-header__text">
          {eyebrow && <p class="page-header__eyebrow">{eyebrow}</p>}
          <h1 ref={h1} tabIndex={-1}>{title}</h1>
          {description && <p class="page-header__desc">{description}</p>}
        </div>
        {actions && <div class="page-header__actions">{actions}</div>}
      </header>
      {children}
    </div>
  );
}

/** Section d’une page : titre, information complémentaire, actions, puis contenu. */
export function Section({ title, id, meta, actions, children, class: cls }) {
  return (
    <section class={cx('section', cls)} aria-labelledby={id}>
      {(title || actions) && (
        <header class="section__header">
          <div class="section__title">
            {title && <h2 id={id}>{title}</h2>}
            {meta && <span class="section__meta">{meta}</span>}
          </div>
          {actions && <div class="section__actions">{actions}</div>}
        </header>
      )}
      {children}
    </section>
  );
}

/** Surtitre en petites capitales (au-dessus d’un titre ou d’un groupe). */
export function Eyebrow({ children }) {
  return <p class="page-header__eyebrow">{children}</p>;
}
