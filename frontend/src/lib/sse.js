import { signal } from '@preact/signals';
import { emit } from './bus.js';
import { EventType } from './contracts.js';

/* ---------- Flux temps réel Server-Sent Events (/api/events) ---------- */
// Chaque événement du serveur est relayé sur le bus sous son propre nom (`EventType` du contrat) ;
// l'état de la connexion l'est sous `sse:open`, `sse:down` et `sse:reconnected`.
export const sseConnected = signal(false);
let stream = null, hasOpenedOnce = false, lastAuthProbe = 0;

function checkExpiredSession() {
  const now = Date.now();
  if (now - lastAuthProbe < 10000) return;
  lastAuthProbe = now;
  fetch('/api/auth/session').then(r => r.ok ? r.json() : null).then(s => {
    if (s && s.auth && !s.authenticated) {
      location.assign('/login.html?next=' + encodeURIComponent(location.pathname + location.search + location.hash));
    }
  }).catch(() => { /* serveur momentanément indisponible */ });
}

export function connectEvents() {
  if (stream || typeof EventSource === 'undefined') return;
  const es = new EventSource('/api/events');
  stream = es;
  es.addEventListener('open', () => {
    const wasDown = !sseConnected.value;
    const reconnected = hasOpenedOnce && wasDown;
    hasOpenedOnce = true;
    sseConnected.value = true;
    if (wasDown) emit('sse:open');
    if (reconnected) emit('sse:reconnected');
  });
  es.addEventListener('error', () => {
    if (sseConnected.value) { sseConnected.value = false; emit('sse:down'); }
    checkExpiredSession();
  });
  for (const type of Object.values(EventType)) {
    if (type === EventType.CONNECTED) continue;
    es.addEventListener(type, ev => {
      try { emit(type, JSON.parse(ev.data)); } catch { /* trame invalide ignorée */ }
    });
  }
  addEventListener('pagehide', () => { es.close(); stream = null; sseConnected.value = false; });
}
