import { useEffect, useState } from 'preact/hooks';

/**
 * Secondes restantes d'un compte à rebours (pause demandée par une source avant de réessayer).
 * `request` : nombre de secondes, ou objet { seconds } pour relancer le même délai deux fois de suite ; null : aucun
 * compte à rebours (renvoie null). Le compte repart à chaque nouvelle valeur de `request`.
 */
export function useCountdown(request) {
  const seconds = request == null ? null : typeof request === 'number' ? request : request.seconds;
  const [left, setLeft] = useState(seconds);
  useEffect(() => {
    setLeft(seconds);
    if (!seconds) return undefined;
    const started = Date.now();
    const timer = setInterval(() => {
      const rest = Math.max(0, seconds - Math.round((Date.now() - started) / 1000));
      setLeft(rest);
      if (!rest) clearInterval(timer);
    }, 1000);
    return () => clearInterval(timer);
  }, [request]);
  return left;
}
