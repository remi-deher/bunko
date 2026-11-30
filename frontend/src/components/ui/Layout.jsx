import './Layout.css';

const space = n => n === undefined ? undefined : `var(--space-${n})`;

/** Empile ses enfants verticalement avec un espacement régulier (gap : cran de l’échelle 1 à 10). */
export function Stack({ as: Tag = 'div', gap = 4, class: cls, children, ...rest }) {
  return <Tag class={'stack' + (cls ? ' ' + cls : '')} style={{ '--gap': space(gap) }} {...rest}>{children}</Tag>;
}

/** Aligne ses enfants en ligne, avec retour à la ligne. justify : start | between | end ; align : center | start | end | baseline. */
export function Cluster({ as: Tag = 'div', gap = 3, justify = 'start', align = 'center', class: cls, children, ...rest }) {
  return <Tag class={`cluster cluster--${justify} cluster--a-${align}` + (cls ? ' ' + cls : '')} style={{ '--gap': space(gap) }} {...rest}>{children}</Tag>;
}

/** Grille adaptative : autant de colonnes que possible, chacune au moins `min` de large. */
export function Grid({ as: Tag = 'div', min = '240px', gap = 4, class: cls, children, ...rest }) {
  return <Tag class={'grid' + (cls ? ' ' + cls : '')} style={{ '--gap': space(gap), '--min': min }} {...rest}>{children}</Tag>;
}
