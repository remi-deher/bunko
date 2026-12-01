import { useEffect, useState } from 'preact/hooks';
import { coverSrc } from '../../lib/util.js';
import './Cover.css';

/** Couverture d’une série ; à défaut (ou si l’image échoue), l’initiale du titre. size : xs | sm | md | lg | xl | fill */
export function Cover({ title, src, size = 'md', children }) {
  const [failed, setFailed] = useState(false);
  useEffect(() => setFailed(false), [src]);
  const initial = (title || '?').trim().charAt(0).toUpperCase();
  return (
    <div class={`cover cover--${size}`}>
      {src && !failed
        ? <img src={coverSrc(src)} alt={`Couverture de ${title}`} loading="lazy" referrerpolicy="no-referrer" onError={() => setFailed(true)} />
        : <span class="cover__initial" aria-hidden="true">{initial}</span>}
      {children}
    </div>
  );
}
