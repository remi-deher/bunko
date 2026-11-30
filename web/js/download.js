import { api, post, quiet } from './api.js';
import { selected, stateOf, syncChecks } from './chapters.js';
import { refreshJobs } from './jobs.js';
import { refreshCurrentSeries, showSeries } from './series.js';
import { app, detailPath, sameSeries, shortOf } from './state.js';
import { S } from './store.js';
import { $, $$, el, num, plural, setText } from './util.js';

/* ---------- Préréglages de format (par série, avec repli sur le dernier choix) ---------- */
export function applyPrefs(url) {
  const all = S.prefs, p = all[url] || all['*'];
  setText('#prefs-note', p ? (all[url] ? 'Réglages repris de votre dernier téléchargement de cette série.' : 'Réglages repris de votre dernier choix.') : '');
  if (!p) return;
  for (const k of ['lecture', 'format', 'grouping']) { const i = document.querySelector(`input[name=${k}][value="${p[k]}"]`); if (i) i.checked = true; }
  if (p.size >= 1 && p.size <= 1000) $('#size').value = p.size;
}
export function savePrefs() {
  if (!app.current) return;
  const f = formState(), p = { lecture: f.lecture, format: f.format, grouping: f.grouping, size: f.size >= 1 && f.size <= 1000 ? f.size : 10 };
  S.prefs[app.current.url] = p; S.prefs['*'] = p;
  clearTimeout(savePrefs.t); const url = app.current.url; savePrefs.t = setTimeout(() => quiet(post('/api/state/prefs', { url, ...p })), 500);
  setText('#prefs-note', 'Réglages mémorisés pour la prochaine fois.');
}

/* ---------- Résumé avant lancement ---------- */
export function describeChapters(list) {
  const order = new Map(app.current.chapters.map((n, i) => [n, i]));
  const sorted = [...list].sort((a, b) => order.get(a) - order.get(b));
  const runs = [];
  for (const n of sorted) {
    const last = runs[runs.length - 1];
    if (last && order.get(n) === order.get(last[1]) + 1) last[1] = n; else runs.push([n, n]);
  }
  const txt = runs.slice(0, 4).map(([a, b]) => a === b ? a : `${a} à ${b}`).join(', ') + (runs.length > 4 ? ` … (${runs.length} plages)` : '');
  return (list.length === 1 ? 'chapitre ' : 'chapitres ') + txt;
}
export const val = name => (document.querySelector(`input[name=${name}]:checked`) || {}).value;
export function formState() {
  const grouping = val('grouping'), size = Math.floor(num($('#size').value));
  return { grouping, size, format: val('format'), lecture: val('lecture') };
}
// Fiche unifiée : répartition des chapitres sélectionnés entre les sources (même règle que le serveur, qui fait foi).
export function planGroup(list) {
  const order = [app.current.preferred, ...app.current.members.map(m => m.url).filter(u => u !== app.current.preferred)];
  const srcOf = Object.fromEntries(app.current.members.map(m => [m.url, m.source]));
  const lists = Object.fromEntries(app.current.members.map(m => [m.url, new Set(m.chapter_list)]));
  const redo = $('#redo').checked, plan = {}, skipped = [];
  for (const ch of list) {
    const st = stateOf(ch);
    if (st.state === 'en-cours' || st.state === 'en-attente') { skipped.push([ch, 'déjà dans une tâche active']); continue; }
    let cands = order.filter(u => lists[u].has(ch));
    if (st.state === 'telecharge') {
      if (!redo) { skipped.push([ch, `déjà téléchargé (${shortOf(st.source)})`]); continue; }
      cands = cands.filter(u => (st.per_source || {})[srcOf[u]] !== 'telecharge');
      if (!cands.length) { skipped.push([ch, 'déjà téléchargé, aucune autre source']); continue; }
    }
    (plan[cands[0]] = plan[cands[0]] || []).push(ch);
  }
  return { plan, skipped, order, srcOf };
}
export function planText(gp) {
  const bits = [];
  for (const u of gp.order) if (gp.plan[u]) bits.push(`${plural(gp.plan[u].length, 'chapitre', 'chapitres')} depuis ${gp.srcOf[u]}${u !== gp.order[0] ? ' (repli)' : ''}`);
  if (gp.skipped.length) bits.push(`${plural(gp.skipped.length, 'chapitre ignoré', 'chapitres ignorés')} (${[...new Set(gp.skipped.map(x => x[1]))].join(' ; ')})`);
  return bits.join(' · ') || 'Rien à télécharger.';
}
export function renderPrefSource() {
  const field = $('#pref-field'); field.hidden = !app.current.group;
  if (!app.current.group) return;
  const seg = $('#pref-seg'); seg.replaceChildren();
  const members = [...app.current.members].sort((x, y) => x.source.localeCompare(y.source));
  seg.className = 'seg c' + members.length;
  for (const m of members) {
    const lab = el('label'); lab.title = plural(m.chapters, 'chapitre', 'chapitres');
    const inp = el('input'); inp.type = 'radio'; inp.name = 'preferred'; inp.value = m.url; inp.checked = m.url === app.current.preferred;
    inp.onchange = () => choosePreferred(m.url);
    lab.append(inp, m.source); seg.append(lab);
  }
}
export async function choosePreferred(url) {
  const target = app.current; if (!target || !target.group || url === target.preferred) return;
  try {
    await post(`/api/groups/${target.id}/preferred`, { url });
    const d = await api(detailPath(target));
    if (app.current && sameSeries(app.current, d)) { const keep = new Set(selected); showSeries(d); keep.forEach(n => d.chapters.includes(n) && selected.add(n)); syncChecks(); }
  } catch (err) { setText('#job-status', err.message); renderPrefSource(); }
}
export function updateSummary() {
  if (!app.current) return;
  const n = selected.size, gp = app.current.group ? planGroup([...selected]) : null;
  const m = gp ? Object.values(gp.plan).reduce((t, l) => t + l.length, 0) : n;  // chapitres réellement à télécharger
  $('#launch').textContent = !n ? 'Lancer le téléchargement' : m ? `Lancer le téléchargement (${plural(m, 'chapitre', 'chapitres')})` : 'Aucun chapitre à télécharger';
  $('#redo-row').hidden = !(gp && [...selected].some(c => stateOf(c).state === 'telecharge'));
  setText('#selected-count', n ? `${plural(n, 'chapitre sélectionné', 'chapitres sélectionnés')} : ${describeChapters([...selected])}.` : 'Aucun chapitre sélectionné. Cochez des chapitres dans la liste.');
  const lots = val('grouping') === 'lots';
  $('#size').disabled = !lots; $('.lot-size').hidden = !lots;
  const f = formState();
  const warn = $('#summary-warn'); warn.textContent = '';
  const planEl = $('#summary-plan'); planEl.hidden = !gp || !n; planEl.textContent = gp && n ? planText(gp) : '';
  if (!n) { setText('#summary', 'Sélectionnez au moins un chapitre pour voir le résumé.'); return; }
  const k = gp ? Object.keys(gp.plan).length : 1;
  let group;
  if (!m) group = 'aucun fichier';
  else if (f.grouping === 'chapitre') group = plural(m, 'fichier', 'fichiers') + ' (un par chapitre)';
  else if (f.grouping === 'ensemble') group = k > 1 ? `${k} livres (un par source)` : '1 livre';
  else if (!(f.size >= 1 && f.size <= 1000)) { setText('#summary', 'Indiquez un nombre de chapitres par livre entre 1 et 1000.'); warn.textContent = 'Le regroupement par livres n’est pas valide.'; return; }
  else if (gp) {
    const books = Object.values(gp.plan).reduce((t, l) => t + Math.ceil(l.length / f.size), 0);
    group = books === 1 ? '1 livre' : `${books} livres de ${f.size} chapitres au plus (par source)`;
  } else {
    const books = Math.ceil(n / f.size), rest = n % f.size;
    group = f.size >= n ? '1 livre' : `${books} livres de ${f.size} chapitres` + (rest ? ` (le dernier : ${plural(rest, 'chapitre', 'chapitres')})` : '');
  }
  const fmt = { cbz: 'CBZ', pdf: 'PDF', 'les-deux': 'CBZ et PDF' }[f.format];
  setText('#summary', `${app.current.title} · ${describeChapters([...selected])} · ${f.lecture} · ${fmt} · ${group}`);
  const done = [...selected].filter(c => stateOf(c).state === 'telecharge').length;
  const check = [...selected].filter(c => ['incertain', 'erreur', 'interrompu'].includes(stateOf(c).state)).length;
  const bits = [];
  if (done && !gp) bits.push(`${plural(done, 'chapitre sélectionné est déjà téléchargé', 'chapitres sélectionnés sont déjà téléchargés')} : les fichiers existants seront conservés, pas recréés.`);
  if (check) bits.push(`${plural(check, 'chapitre est', 'chapitres sont')} à vérifier (erreur, interruption ou état incertain).`);
  warn.textContent = bits.join(' ');
}
$('#redo').addEventListener('change', updateSummary);
$$('#job-form input[type=radio], #size').forEach(i => i.addEventListener('input', () => { updateSummary(); savePrefs(); }));

$('#job-form').addEventListener('submit', async e => {
  e.preventDefault();
  if (!app.current) return;
  if (!selected.size) { setText('#job-status', 'Sélectionnez au moins un chapitre.'); return; }
  const f = formState();
  if (f.grouping === 'lots' && !(f.size >= 1 && f.size <= 1000)) { setText('#job-status', 'Nombre de chapitres par livre invalide.'); return; }
  const button = $('#launch'); button.disabled = true; setText('#job-status', 'Envoi…');
  try {
    const base = { chapters: [...selected], format: f.format, lecture: f.lecture, grouping: f.grouping, size: f.grouping === 'lots' ? f.size : null };
    const body = app.current.group
      ? { ...base, group: app.current.id, prefer: app.current.preferred, redo: $('#redo').checked ? [...selected].filter(c => stateOf(c).state === 'telecharge') : [] }
      : { ...base, url: app.current.url };
    const r = await post('/api/jobs', body);
    setText('#job-status', '');
    await refreshJobs(true);
    const status = $('#job-status');
    const ids = r.ids || [r.id];
    let msg = ids.length > 1 ? `${ids.length} tâches ajoutées (n°${ids.join(', n°')}). ` : `Tâche n°${r.id} ajoutée. `;
    if (r.skipped && r.skipped.length) msg += `${plural(r.skipped.length, 'chapitre ignoré', 'chapitres ignorés')}. `;
    status.replaceChildren(el('span', msg));
    const a = el('a', 'Suivre dans Téléchargements'); a.href = '#/telechargements'; status.append(a);
    refreshCurrentSeries();
  } catch (err) { setText('#job-status', err.message); } finally { button.disabled = false; }
});
