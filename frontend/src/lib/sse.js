import { signal } from '@preact/signals';
import { emit } from './bus.js';

/* ---------- Flux temps réel Server-Sent Events (/api/events) ---------- */
export const sseConnected = signal(false);
let stream = null;

export function connectEvents() {
  if (stream || typeof EventSource === 'undefined') return;
  const es = new EventSource('/api/events');
  stream = es;
  const relay = (sseName, busName) => es.addEventListener(sseName, ev => {
    try { emit(busName, JSON.parse(ev.data)); } catch { /* trame invalide ignorée */ }
  });
  es.addEventListener('open', () => {
    const wasDown = !sseConnected.value;
    sseConnected.value = true;
    if (wasDown) emit('sse:open');
  });
  es.addEventListener('error', () => {
    if (sseConnected.value) { sseConnected.value = false; emit('sse:down'); }
  });
  relay('job.updated', 'sse:job');
  relay('job.progress', 'sse:job-progress');
  relay('refresh.updated', 'sse:refresh');
  relay('library.updated', 'sse:library');
  relay('series.new_chapters', 'sse:new-chapters');
  relay('follow.note', 'sse:follow-note');
  addEventListener('pagehide', () => { es.close(); stream = null; sseConnected.value = false; });
}
