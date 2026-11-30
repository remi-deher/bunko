import { api, post } from './api.js';
import { selected, syncChecks } from './chapters.js';
import { sseState } from './events.js';
import { newSeriesLibrary } from './libraries.js';
import { app, detailPath, emit, on, sameSeries } from './state.js';
import { $, plural, setText } from './util.js';

/* ---------- Actualisation (états intermédiaires en direct via SSE + repli, annulation, réessai limité) ---------- */
// ui : { update(state) } ; renvoie l'état final (done | error | cancelled).
export const refreshRun = { id: null };
const refreshWaiters = new Map();
on('sse:refresh', st => { const wake = refreshWaiters.get(st.id); if (wake) wake(st); });

export async function runRefresh(url, title, ui) {
  let st = await post('/api/series/refresh', { url, title, library_id: newSeriesLibrary() });
  const id = st.id;
  refreshRun.id = id; ui.update(st);
  try {
    while (st.status === 'running') {
      const pushed = await new Promise(resolve => {
        const timer = setTimeout(() => { refreshWaiters.delete(id); resolve(null); }, sseState.connected ? 3000 : 1000);
        refreshWaiters.set(id, next => { clearTimeout(timer); refreshWaiters.delete(id); resolve(next); });
      });
      if (refreshRun.id !== id) return { status: 'cancelled', superseded: true };
      if (pushed) st = pushed;
      else {
        try { st = await api('/api/series/refresh/' + id); } catch (e) { st = { ...st, status: 'error', error: e.message, retry_after: 0 }; }
      }
      ui.update(st);
    }
  } finally { refreshWaiters.delete(id); }
  return st;
}
export async function cancelRefresh() {
  const id = refreshRun.id; if (!id) return;
  refreshRun.id = null;
  try { await post(`/api/series/refresh/${id}/cancel`); } catch { /* déjà terminée */ }
}
export function countdown(button, label, seconds) {
  clearInterval(button._t);
  let left = seconds;
  const tick = () => { button.disabled = left > 0; button.textContent = left > 0 ? `${label} (dans ${left} s)` : label; if (left-- <= 0) clearInterval(button._t); };
  tick(); if (seconds > 0) button._t = setInterval(tick, 1000);
}
let lastLivePhase = '';
export function announce(st) { if (st.phase !== lastLivePhase) { lastLivePhase = st.phase; setText('#refresh-live', st.message); } }
export function failText(st) {
  return st.error.replace(/\s*$/, m => /[.!?]$/.test(st.error.trim()) ? '' : '.') + (st.failures >= 3 ? ' Plusieurs essais ont échoué : laissez passer un peu de temps avant de réessayer.' : '');
}

let refreshStop = false;
export async function refreshSeries() {
  if (!app.current) return;
  const target = app.current, group = !!target.group;
  const members = group ? target.members : [{ url: target.url, source: target.source }];
  const b = $('#refresh'), cancel = $('#refresh-cancel'), retry = $('#refresh-retry');
  b.disabled = true; retry.hidden = true; cancel.hidden = false; cancel.disabled = false; lastLivePhase = ''; refreshStop = false;
  setText('#refresh-status', 'Ouverture de la série…');
  const before = target.chapters.length; let cooling = false, retryAfter = 0; const problems = [];
  try {
    for (const m of members) {  // une source après l’autre : chacune peut mettre du temps (vérification de sécurité)
      if (refreshStop) break;
      const prefix = group ? `${m.source} : ` : '';
      const st = await runRefresh(m.url, null, { update: s => { setText('#refresh-status', prefix + s.message); announce(s); } });
      if (st.superseded || st.status === 'cancelled') { refreshStop = true; break; }
      if (st.status !== 'done') { problems.push(prefix + failText(st)); retryAfter = Math.max(retryAfter, st.retry_after || 0); }
    }
    if (refreshStop) setText('#refresh-status', 'Attente annulée. La liste précédente est conservée.');
    else {
      if (problems.length < members.length) {  // au moins une liste a été actualisée
        const d = await api(detailPath(target));
        if (app.current && sameSeries(app.current, d)) { const keep = new Set(selected); emit('series:show', d); keep.forEach(n => d.chapters.includes(n) && selected.add(n)); syncChecks(); }
        const diff = d.chapters.length - before;
        const ok = diff > 0 ? `${plural(diff, 'nouveau chapitre trouvé', 'nouveaux chapitres trouvés')}.` : 'Liste à jour, aucun nouveau chapitre.';
        setText('#refresh-status', problems.length ? `${ok} Actualisation impossible : ${problems.join(' · ')} La liste précédente de cette source est conservée.` : ok);
      } else setText('#refresh-status', 'Actualisation impossible : ' + problems.join(' · ') + ' La liste précédente est conservée.');
      if (problems.length) {
        retry.hidden = false; countdown(retry, 'Réessayer', retryAfter);
        if (retryAfter) { cooling = true; setTimeout(() => { b.disabled = false; }, retryAfter * 1000); }
      }
    }
  } catch (err) {
    setText('#refresh-status', 'Actualisation impossible : ' + err.message + ' La liste précédente est conservée.');
    retry.hidden = false; countdown(retry, 'Réessayer', 0);
  } finally { if (!cooling) b.disabled = false; cancel.hidden = true; }
}
$('#refresh').addEventListener('click', refreshSeries);
$('#refresh-retry').addEventListener('click', refreshSeries);
$('#refresh-cancel').addEventListener('click', async e => { e.currentTarget.disabled = true; refreshStop = true; await cancelRefresh(); setText('#refresh-status', 'Annulation…'); });
