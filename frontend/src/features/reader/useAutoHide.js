import { useEffect, useState } from 'preact/hooks';

const EDGE = 80;  // px : haut et bas de l’écran où la souris fait apparaître les barres
const DELAY = 2500;
const BARS = '.reader__bar, .reader__dock';

/**
 * Barres de la visionneuse, qui se masquent seules dès qu’il y a des pages (`enabled`) : la souris en haut ou en bas, ou le clavier dans une barre,
 * les fait apparaître et les garde ; sinon elles partent après un court délai (aussi après un clic ou un toucher). Les
 * touchers et balayages ne comptent pas comme un survol. `keep` : un panneau ouvert les garde. Renvoie les gestionnaires
 * à poser sur la surface.
 */
export function useAutoHide({ enabled, chrome, setChrome, keep, surface, req }) {
  const [near, setNear] = useState(false), [activity, setActivity] = useState(0);
  useEffect(() => { setNear(false); }, [req, enabled]);
  useEffect(() => {
    if (!enabled || !chrome || near || keep) return;
    const timer = setTimeout(() => {
      if (surface.current?.querySelector('.menu__list')) setActivity(n => n + 1);  // menu ouvert : on attend
      else setChrome(false);
    }, DELAY);
    return () => clearTimeout(timer);
  }, [enabled, chrome, near, keep, activity, req]);
  if (!enabled) return {};
  const hold = on => { setNear(on); if (on) setChrome(true); };
  const touched = e => { if (e.target.closest(BARS)) setActivity(n => n + 1); };  // réglage au doigt : le délai repart
  return {
    onPointerMove: e => {
      if (e.pointerType !== 'mouse') return;
      const box = e.currentTarget.getBoundingClientRect(), y = e.clientY - box.top;
      const on = y < EDGE || y > box.height - EDGE || Boolean(e.target.closest(BARS));
      if (on !== near || (on && !chrome)) hold(on);
    },
    onPointerLeave: e => { if (e.pointerType === 'mouse') setNear(false); },
    onPointerDown: touched,
    onInput: touched,
    onfocusin: e => { if (e.target.closest(BARS) && e.target.matches(':focus-visible')) hold(true); },
    onfocusout: e => { if (e.target.closest(BARS) && !e.relatedTarget?.closest?.(BARS)) setNear(false); },
  };
}
