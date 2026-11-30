import { emit } from './state.js';

/* ---------- Flux temps réel Server-Sent Events (/api/events) ---------- */
export const sseState = { connected: false, stream: null };

export function connectEvents() {
  if (sseState.stream || typeof EventSource === 'undefined') return;
  const es = new EventSource('/api/events');
  sseState.stream = es;
  const relay = (sseName, busName) => es.addEventListener(sseName, ev => {
    try { emit(busName, JSON.parse(ev.data)); } catch { /* trame invalide ignorée */ }
  });
  es.addEventListener('open', () => {
    const wasDown = !sseState.connected;
    sseState.connected = true;
    if (wasDown) emit('sse:open');
  });
  es.addEventListener('error', () => {
    if (sseState.connected) { sseState.connected = false; emit('sse:down'); }
  });
  relay('job.updated', 'sse:job');
  relay('job.progress', 'sse:job-progress');
  relay('refresh.updated', 'sse:refresh');
  relay('library.updated', 'sse:library');
  relay('series.new_chapters', 'sse:new-chapters');
  relay('follow.note', 'sse:follow-note');
  addEventListener('pagehide', () => { es.close(); sseState.stream = null; sseState.connected = false; });
}
