import { useEffect, useRef, useState } from 'preact/hooks';
import { api } from '../../lib/api.js';
import { RefreshStatus } from '../../lib/contracts.js';
import { plural } from '../../lib/util.js';
import { cancelRefresh, current, detailPath, failText, runRefresh, sameSeries, showSeries } from './store.js';

/**
 * Actualisation de la liste des chapitres depuis les sources (une source après l’autre pour une fiche unifiée).
 * Renvoie { running, status, live, retryIn, cooling, refresh(), cancel() }.
 */
export function useRefresh() {
  const [s, setS] = useState({ running: false, status: '', live: '', retryIn: null, cooling: false });
  const stop = useRef(false), phase = useRef(''), timer = useRef(null);
  const patch = p => setS(x => ({ ...x, ...p }));
  useEffect(() => () => clearInterval(timer.current), []);

  // Compte à rebours avant de pouvoir réessayer (la source a demandé une pause).
  function countdown(seconds) {
    clearInterval(timer.current);
    patch({ retryIn: seconds, cooling: seconds > 0 });
    if (seconds <= 0) return;
    let left = seconds;
    timer.current = setInterval(() => { left--; patch({ retryIn: left, cooling: left > 0 }); if (left <= 0) clearInterval(timer.current); }, 1000);
  }

  async function refresh() {
    const target = current.value; if (!target) return;
    const group = !!target.group, members = group ? target.members : [{ url: target.url, source: target.source }];
    stop.current = false; phase.current = '';
    patch({ running: true, status: 'Ouverture de la série…', retryIn: null });
    const before = target.chapters.length, problems = []; let retryAfter = 0;
    try {
      for (const m of members) {
        if (stop.current) break;
        const prefix = group ? `${m.source} : ` : '';
        const st = await runRefresh(m.url, null, x => {
          patch({ status: prefix + x.message });
          if (x.phase !== phase.current) { phase.current = x.phase; patch({ live: x.message }); }
        });
        if (st.superseded || st.status === RefreshStatus.CANCELLED) { stop.current = true; break; }
        if (st.status !== RefreshStatus.DONE) { problems.push(prefix + failText(st)); retryAfter = Math.max(retryAfter, st.retry_after || 0); }
      }
      if (stop.current) { patch({ status: 'Attente annulée. La liste précédente est conservée.' }); return; }
      if (problems.length < members.length) {  // au moins une liste a été actualisée
        const d = await api(detailPath(target));
        if (current.value && sameSeries(current.value, d)) showSeries(d, true);
        const diff = d.chapters.length - before;
        const ok = diff > 0 ? `${plural(diff, 'nouveau chapitre trouvé', 'nouveaux chapitres trouvés')}.` : 'Liste à jour, aucun nouveau chapitre.';
        patch({ status: problems.length ? `${ok} Actualisation impossible : ${problems.join(' · ')} La liste précédente de cette source est conservée.` : ok });
      } else patch({ status: 'Actualisation impossible : ' + problems.join(' · ') + ' La liste précédente est conservée.' });
      if (problems.length) countdown(retryAfter);
    } catch (err) {
      patch({ status: 'Actualisation impossible : ' + err.message + ' La liste précédente est conservée.' });
      countdown(0);
    } finally { patch({ running: false }); }
  }

  async function cancel() { stop.current = true; patch({ status: 'Annulation…' }); await cancelRefresh(); }
  return { ...s, refresh, cancel };
}
