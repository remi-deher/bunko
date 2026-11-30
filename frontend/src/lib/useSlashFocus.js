import { useEffect } from 'preact/hooks';

// « / » place le curseur dans le champ donné, sauf pendant une saisie.
export function useSlashFocus(onSlash) {
  useEffect(() => {
    const handler = e => {
      if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey) return;
      if (/^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement.tagName) || document.querySelector('dialog[open]')) return;
      e.preventDefault(); onSlash();
    };
    document.addEventListener('keydown', handler);
    return () => document.removeEventListener('keydown', handler);
  }, []);
}
