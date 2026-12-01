import { signal } from '@preact/signals';
import { emit } from './bus.js';

/* ---------- Flux temps réel Server-Sent Events (/api/events) ---------- */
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
  const relay = (sseName, busName) => es.addEventListener(sseName, ev => {
    try { emit(busName, JSON.parse(ev.data)); } catch { /* trame invalide ignorée */ }
  });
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
  relay('job.updated', 'sse:job');
  relay('job.progress', 'sse:job-progress');
  relay('refresh.updated', 'sse:refresh');
  relay('library.updated', 'sse:library');
  relay('series.new_chapters', 'sse:new-chapters');
  relay('follow.note', 'sse:follow-note');
  addEventListener('pagehide', () => { es.close(); stream = null; sseConnected.value = false; });
}
