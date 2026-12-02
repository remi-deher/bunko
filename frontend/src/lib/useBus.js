import { useEffect, useRef } from 'preact/hooks';
import { on } from './bus.js';

// Abonne le composant affiché aux événements du bus ({ nom: fonction }), désabonné à sa disparition. Les fonctions du
// dernier rendu sont celles appelées : elles voient l'état courant du composant.
export function useBus(handlers) {
  const latest = useRef(handlers);
  latest.current = handlers;
  useEffect(() => {
    const offs = Object.keys(latest.current).map(name => on(name, detail => latest.current[name]?.(detail)));
    return () => offs.forEach(off => off());
  }, []);
}
