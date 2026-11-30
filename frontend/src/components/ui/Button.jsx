import { Icon } from './Icon.jsx';
import './Button.css';

/**
 * Bouton ou lien d’aspect bouton (si `href` est fourni).
 * variant : primary | secondary | ghost | accent | outline-dark (sur fond sombre)
 * size : sm | md | lg ; block : pleine largeur ; icon : nom d’icône placé avant le texte.
 */
export function Button({ variant = 'primary', size = 'md', block, icon, iconOnly, href, type = 'button', class: cls, children, ...rest }) {
  const className = ['btn', `btn--${variant}`, `btn--${size}`, block && 'btn--block', iconOnly && 'btn--icon', cls].filter(Boolean).join(' ');
  const content = <>{icon && <Icon name={icon} size={size === 'sm' ? 16 : 18} />}{children}</>;
  if (href !== undefined) return <a class={className} href={href} {...rest}>{content}</a>;
  return <button class={className} type={type} {...rest}>{content}</button>;
}
