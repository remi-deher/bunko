import { api, post } from './api.js';
import { coverEl, empty } from './components.js';
import { sseState } from './events.js';
import { setActiveJobs, setAttention } from './shell.js';
import { app, emit, on, seriesLink } from './state.js';
import { $, el, fmtDuration, plural, setText } from './util.js';

/* ---------- File de téléchargements ---------- */
export const STATUS = {
  'en attente': ['En attente', 'st-wait'], 'en cours': ['En cours', 'st-run'], 'terminé': ['Terminée', 'st-done'],
  interrompu: ['Interrompue', 'st-err'], 'annulé': ['Annulée', 'st-warn'], erreur: ['Erreur', 'st-err'],
};
let lastJobs = '', lastRows = [], pollTimer = null;
const isActive = r => r.status === 'en attente' || r.status === 'en cours';
function schedulePoll(ms) {
  clearTimeout(pollTimer); pollTimer = null;
  if (ms > 0) pollTimer = setTimeout(() => { pollTimer = null; if (!document.hidden) refreshJobs(false); }, ms);
}
export const openDetails = new Set();
export const etaSamples = new Map();
export function etaText(row, frac) {
  const now = Date.now(); let s = etaSamples.get(row.id);
  if (!s) { etaSamples.set(row.id, { t: now, f: frac }); return ''; }
  if (frac < s.f) { etaSamples.set(row.id, { t: now, f: frac }); return ''; }
  const dt = (now - s.t) / 1000, df = frac - s.f;
  if (dt < 8 || df < 0.02) return '';
  return ` · ≈ ${fmtDuration((1 - frac) * dt / df)} restantes`;
}

export function jobSummary(row) {
  const ch = row.selection.split(',');
  const grouping = row.grouping === 'chapitre' ? 'un fichier par chapitre' : row.grouping === 'ensemble' ? 'un seul livre' : `livres de ${row.size} chapitres`;
  const fmt = { cbz: 'CBZ', pdf: 'PDF', 'les-deux': 'CBZ et PDF' }[row.format] || row.format;
  const range = ch.length > 3 ? `${plural(ch.length, 'chapitre', 'chapitres')} (${ch[0]} à ${ch[ch.length - 1]})` : `chapitre${ch.length > 1 ? 's' : ''} ${ch.join(', ')}`;
  return `${range} · ${row.lecture} · ${fmt} · ${grouping}`;
}
export function lastError(row) {
  const lines = (row.detail || '').split('\n').filter(Boolean);
  const l = [...lines].reverse().find(x => /erreur|impossible|bloqu|403/i.test(x));
  return l ? l.trim() : '';
}
const fracOf = row => { const p = row.progress || {}; return p.started ? Math.min(.99, (p.started - 1 + (p.image && p.images ? p.image / p.images : 0)) / row.chapter_count) : null; };
const coverOf = row => (app.libRows.find(r => r.url === row.url) || {}).cover || null;
export async function jobAction(path, id) {
  try { await post(`/api/jobs/${id}/${path}`); } catch (e) { setText('#jobs-status', e.message); }
  refreshJobs(true);
}
const button = (text, cls, fn, title) => { const b = el('button', text, cls); b.type = 'button'; if (title) b.title = title; b.onclick = fn; return b; };
const titleLink = (row, tag) => { const h = el(tag), a = el('a', row.title); a.href = seriesLink(row.url); h.append(a); return h; };

// Carte d’une tâche en cours : plusieurs peuvent s’exécuter en même temps.
function runCard(row) {
  const p = row.progress || {}, frac = fracOf(row), card = el('article', undefined, 'run-card');
  const body = el('div', undefined, 'run-body'), tags = el('div', undefined, 'result-tags');
  tags.append(el('span', row.source, 'source-tag'), el('span', `n°${row.id}`, 'muted'));
  const bar = el('div', undefined, 'run-bar' + (frac === null ? ' unknown' : '')), fill = el('i'), pc = frac === null ? null : Math.round(frac * 100);
  fill.style.width = Math.max(pc || 0, 3) + '%'; bar.append(fill);
  bar.setAttribute('role', 'progressbar'); bar.setAttribute('aria-valuemin', '0'); bar.setAttribute('aria-valuemax', '100');
  bar.setAttribute('aria-label', pc === null ? 'Progression inconnue' : `Progression estimée : ${pc} %`); if (pc !== null) bar.setAttribute('aria-valuenow', String(pc));
  const nums = el('div', undefined, 'run-nums'), l = el('span'), r = el('span');
  if (frac === null) l.textContent = 'Préparation…';
  else { l.append('Chapitre ', el('b', String(p.chapter)), ` (${Math.min(p.started, row.chapter_count)} sur ${row.chapter_count})` + (p.image ? ` · image ${p.image}/${p.images}` : '')); r.append(el('b', pc + ' %'), etaText(row, frac)); }
  nums.append(l, r);
  const actions = el('div', undefined, 'run-actions');
  actions.append(button('Annuler', 'secondary', () => jobAction('cancel', row.id), 'Les images déjà enregistrées sont conservées.'));
  card.append(coverEl({ title: row.title, cover: coverOf(row) }), body);
  body.append(el('span', 'EN COURS', 'live'), titleLink(row, 'h3'), tags, el('p', jobSummary(row), 'muted'), bar, nums, actions);
  return card;
}

// Ligne d’une tâche en attente ou terminée.
function jobRow(row, { pos, linked } = {}) {
  const d = el('article', undefined, 'job' + (row.status === 'erreur' ? ' error' : '') + (linked ? ' linked' : ''));
  const top = el('div', undefined, 'job-top'), main = el('div', undefined, 'job-main'), tags = el('div', undefined, 'result-tags');
  tags.append(el('span', row.source, 'source-tag'), el('span', `n°${row.id} · ${hourOf(row)}`, 'muted'));
  main.append(titleLink(row, 'h3'), tags);
  if (pos) top.append(Object.assign(el('span', String(pos), 'job-pos'), { title: 'Position dans la file' }));
  const [lab, cls] = STATUS[row.status] || [row.status, ''];
  top.append(coverEl({ title: row.title, cover: coverOf(row) }), main, el('span', lab, 'state ' + cls));
  d.append(top, el('p', jobSummary(row), 'muted'));
  if (row.status === 'en attente') d.append(el('p', 'Dans la file, démarrera dès qu’une place se libère.', 'muted'));
  if (row.status === 'terminé') d.append(el('p', `${plural(row.chapter_count, 'chapitre traité', 'chapitres traités')}.`, 'muted'));
  if (row.status === 'interrompu' || row.status === 'annulé') d.append(el('p', 'Les images déjà enregistrées sont conservées. Aucun livre incomplet n’a été créé pour la suite.', 'muted'));
  if (row.status === 'erreur') { const e = lastError(row); d.append(el('p', 'La tâche ne s’est pas terminée correctement' + (e ? ' : ' + e : '.') + ' Le livre concerné peut être manquant ou incomplet ; consultez les détails.', 'alert-text')); }
  const actions = el('div', undefined, 'actions');
  if (row.status === 'en attente') actions.append(button('Annuler', 'secondary', () => jobAction('cancel', row.id), 'Retirer cette tâche de la file.'));
  if (['interrompu', 'annulé'].includes(row.status)) actions.append(button('▶ Reprendre', '', () => jobAction('retry', row.id)));
  if (row.status === 'erreur') actions.append(button('↻ Réessayer', '', () => jobAction('retry', row.id)));
  if (row.status === 'terminé') { const l = el('a', 'Voir les livres', 'linkbtn'); l.href = seriesLink(row.url); actions.append(l); }
  if (actions.children.length) d.append(actions);
  if (row.detail) {
    const det = el('details'); det.append(el('summary', 'Détails techniques'), el('pre', row.detail));
    det.open = openDetails.has(row.id);
    det.addEventListener('toggle', () => det.open ? openDetails.add(row.id) : openDetails.delete(row.id));
    d.append(det);
  }
  return d;
}

const hourOf = row => new Date(row.created * 1000).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
export function dayLabel(created, now = new Date()) {
  const d = new Date(created * 1000), start = x => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((start(now) - start(d)) / 86400000);
  if (diff <= 0) return 'Aujourd’hui';
  if (diff === 1) return 'Hier';
  return d.toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' });
}
const HIST = [
  ['all', 'Toutes', () => true], ['done', 'Terminées', r => r.status === 'terminé'],
  ['err', 'Erreurs', r => r.status === 'erreur'], ['stop', 'Annulées', r => r.status === 'annulé' || r.status === 'interrompu'],
];
let histFilter = 'all';

export function renderJobs(rows) {
  const running = rows.filter(r => r.status === 'en cours').sort((a, b) => a.id - b.id);
  const queue = rows.filter(r => r.status === 'en attente').sort((a, b) => a.id - b.id);
  const hist = rows.filter(r => !isActive(r));
  for (const id of [...etaSamples.keys()]) if (!running.some(r => r.id === id)) etaSamples.delete(id);
  const active = running.length + queue.length;
  setActiveJobs(active);
  const badge = $('#active-badge'); badge.hidden = !active; badge.textContent = active; badge.title = plural(active, 'tâche active', 'tâches actives');

  $('#jobs-stats').hidden = !rows.length;
  const stats = $('#jobs-stats'); stats.replaceChildren();
  const today = hist.filter(r => r.status === 'terminé' && dayLabel(r.created) === 'Aujourd’hui').length, errs = hist.filter(r => r.status === 'erreur').length;
  for (const [n, label, cls] of [
    [running.length, running.length > 1 ? 'en cours en parallèle' : 'en cours', running.length ? 'hot' : ''], [queue.length, 'en attente', ''],
    [today, today > 1 ? 'terminées aujourd’hui' : 'terminée aujourd’hui', ''], [errs, errs > 1 ? 'erreurs' : 'erreur', errs ? 'bad' : ''],
  ]) { const t = el('div', undefined, 'lib-stat ' + cls); t.append(el('b', String(n)), el('span', label)); stats.append(t); }

  const empt = $('#jobs-empty'); empt.replaceChildren();
  if (!rows.length) {
    for (const id of ['#jobs-running-wrap', '#jobs-queue-wrap', '#jobs-hist-wrap']) $(id).hidden = true;
    empty(empt, 'Tout est calme', 'Les tâches apparaîtront ici dès que vous lancerez un téléchargement.', { text: 'Choisir une série', href: '#/bibliotheque' }); return;
  }
  $('#jobs-running-wrap').hidden = !running.length;
  setText('#jobs-run-sub', running.length > 1 ? `${running.length} tâches en parallèle` : '');
  const grid = $('#jobs-running'); grid.className = 'run-grid' + (running.length > 1 ? ' multi' : ''); grid.replaceChildren(...running.map(runCard));

  $('#jobs-queue-wrap').hidden = !queue.length;
  setText('#jobs-queue-sub', queue.length ? `${queue.length} à venir` : '');
  const batchSeen = new Set(), seenBefore = r => { const had = r.batch && (batchSeen.has(r.batch) || running.some(x => x.batch === r.batch)); if (r.batch) batchSeen.add(r.batch); return !!had; };
  $('#jobs-queue').replaceChildren(...queue.map((r, i) => jobRow(r, { pos: i + 1, linked: seenBefore(r) })));

  $('#jobs-hist-wrap').hidden = !hist.length;
  const chips = $('#jobs-chips'); chips.replaceChildren();
  for (const [k, label, fn] of HIST) {
    const b = button(label, 'lib-chip', () => { histFilter = k; renderJobs(rows); }); b.setAttribute('aria-pressed', String(histFilter === k));
    b.append(el('em', String(hist.filter(fn).length))); chips.append(b);
  }
  const shown = hist.filter(HIST.find(h => h[0] === histFilter)[2]), box = $('#jobs-history'); box.replaceChildren();
  if (!shown.length) { empty(box, 'Rien dans ce filtre', 'Essayez un autre filtre.'); return; }
  let day = '', list = null;
  for (const r of shown) {
    const dl = dayLabel(r.created);
    if (dl !== day) { day = dl; box.append(el('div', dl.toUpperCase(), 'job-day')); list = el('div', undefined, 'jobs'); box.append(list); }
    list.append(jobRow(r));
  }
}
export async function refreshJobs(force) {
  try {
    const rows = await api('/api/jobs');
    setText('#jobs-status', '');
    const active = rows.some(isActive);
    const sig = JSON.stringify(rows);
    if (sig !== lastJobs || force) {
      const hadActive = lastRows.some(isActive);
      const finished = lastRows.length ? rows.filter(r => { const o = lastRows.find(x => x.id === r.id); return o && o.status !== r.status && ['terminé', 'erreur', 'interrompu'].includes(r.status); }) : [];
      const justFinished = finished.length > 0;
      for (const r of finished.filter(r => r.status !== 'interrompu')) notifyDone(r);
      lastJobs = sig; lastRows = rows;
      renderJobs(rows);
      if ((hadActive || justFinished) && app.current) emit('series:refresh');
    }
    schedulePoll(active && !sseState.connected ? 3000 : 0);
  } catch (err) {
    setText('#jobs-status', 'Impossible d’actualiser la file : ' + err.message);
    if (lastRows.some(isActive) && !sseState.connected) schedulePoll(5000);
  }
}
function applyJobEvent(row) {
  const idx = lastRows.findIndex(x => x.id === row.id);
  const prev = idx >= 0 ? lastRows[idx] : null;
  const next = idx >= 0 ? lastRows.map((x, i) => i === idx ? row : x) : [row, ...lastRows];
  next.sort((a, b) => b.id - a.id);
  if (next.length > 100) next.length = 100;
  lastRows = next; lastJobs = JSON.stringify(lastRows);
  setText('#jobs-status', '');
  renderJobs(lastRows);
  const transitioned = !prev || prev.status !== row.status;
  if (prev && prev.status !== row.status && ['terminé', 'erreur'].includes(row.status)) notifyDone(row);
  if (transitioned && app.current) emit('series:refresh');
}
function applyJobProgress(ev) {
  const row = lastRows.find(x => x.id === ev.id);
  if (!row) { refreshJobs(false); return; }
  row.progress = ev.progress || {};
  row.detail = ev.detail || '';
  lastJobs = JSON.stringify(lastRows);
  renderJobs(lastRows);
}
on('jobs:refresh', () => refreshJobs(true));
on('sse:job', applyJobEvent);
on('sse:job-progress', applyJobProgress);
on('sse:open', () => { schedulePoll(0); refreshJobs(false); });
on('sse:down', () => { if (lastRows.some(isActive)) schedulePoll(3000); });
document.addEventListener('visibilitychange', () => {
  if (!document.hidden && lastRows.some(isActive) && !sseState.connected) refreshJobs(false);
});

export function notifyDone(row) {
  if (!document.hidden) return;
  setAttention(true);
  if (!('Notification' in window) || Notification.permission !== 'granted') return;
  const ok = row.status === 'terminé';
  try { new Notification(ok ? 'Téléchargement terminé' : 'Téléchargement en erreur', { body: `${row.title} · ${jobSummary(row)}` }); } catch { /* notification refusée */ }
}
export function notifUi() {
  const supported = 'Notification' in window, perm = supported ? Notification.permission : 'denied';
  $('#notif-btn').hidden = !supported || perm !== 'default';
  setText('#notif-state', !supported ? '' : perm === 'granted' ? 'Notifications activées : vous serez prévenu quand une tâche se termine.' : perm === 'denied' ? 'Notifications bloquées par le navigateur.' : '');
}
$('#notif-btn').onclick = async () => { try { await Notification.requestPermission(); } catch { /* ignoré */ } notifUi(); };
notifUi();
