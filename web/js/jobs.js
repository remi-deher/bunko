import { api, post } from './api.js';
import { empty } from './components.js';
import { refreshCurrentSeries } from './series.js';
import { setActiveJobs, setAttention } from './shell.js';
import { app, seriesLink } from './state.js';
import { $, el, fmtDuration, plural, setText } from './util.js';

/* ---------- File de téléchargements ---------- */
export const STATUS = {
  'en attente': ['En attente', 'st-wait'], 'en cours': ['En cours', 'st-run'], 'terminé': ['Terminée', 'st-done'],
  interrompu: ['Interrompue', 'st-err'], 'annulé': ['Annulée', 'st-warn'], erreur: ['Erreur', 'st-err'],
};
let lastJobs = '', lastRows = [];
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
export function progressNode(row) {
  const p = row.progress || {};
  const box = el('div', undefined, 'prog');
  if (row.status === 'en cours') {
    const bar = el('progress'); bar.max = 100;
    let text = 'Préparation…';
    if (p.started) {
      const total = row.chapter_count;
      text = `Chapitre ${p.chapter} (${Math.min(p.started, total)} sur ${total})` + (p.image ? ` · image ${p.image}/${p.images}` : '');
      const frac = (p.started - 1 + (p.image && p.images ? p.image / p.images : 0)) / total;
      bar.value = Math.min(99, Math.round(frac * 100));
      bar.setAttribute('aria-label', `Progression estimée : ${bar.value} %`);
      box.append(bar, el('span', `${text} · environ ${bar.value} %${etaText(row, frac)}`, 'muted'));
    } else { bar.setAttribute('aria-label', 'Progression inconnue'); box.append(bar, el('span', text, 'muted')); }
  } else if (row.status === 'en attente') box.append(el('span', 'Dans la file, démarrera après les tâches précédentes.', 'muted'));
  else if (row.status === 'terminé') box.append(el('span', `${plural(row.chapter_count, 'chapitre traité', 'chapitres traités')}.`, 'muted'));
  else if (row.status === 'interrompu' || row.status === 'annulé') box.append(el('span', 'Les images déjà enregistrées sont conservées. Aucun livre incomplet n’a été créé pour la suite.' , 'muted'));
  else if (row.status === 'erreur') { const e = lastError(row); const m = el('span', 'La tâche ne s’est pas terminée correctement' + (e ? ' : ' + e : '.') + ' Le livre concerné peut être manquant ou incomplet ; consultez les détails.', 'alert-text'); box.append(m); }
  return box;
}
export async function jobAction(path, id) {
  try { await post(`/api/jobs/${id}/${path}`); } catch (e) { setText('#jobs-status', e.message); }
  refreshJobs(true);
}
export function renderJobs(rows) {
  const area = $('#jobs');
  const active = rows.filter(r => ['en attente', 'en cours'].includes(r.status)).length;
  const queue = rows.filter(r => ['en attente', 'en cours'].includes(r.status)).sort((a, b) => a.id - b.id);
  for (const id of [...etaSamples.keys()]) if (!queue.some(r => r.id === id && r.status === 'en cours')) etaSamples.delete(id);
  setActiveJobs(active);
  const badge = $('#active-badge'); badge.hidden = !active; badge.textContent = active; badge.title = plural(active, 'tâche active', 'tâches actives');
  if (!rows.length) { empty(area, 'Tout est calme', 'Les tâches apparaîtront ici dès que vous lancerez un téléchargement.', { text: 'Choisir une série', href: '#/bibliotheque' }); return; }
  area.replaceChildren();
  for (const row of rows) {
    const d = el('article', undefined, 'job');
    const head = el('div', undefined, 'job-head');
    const t = el('div'); const h = el('h2'); const a = el('a', row.title); a.href = seriesLink(row.url); h.append(a);
    t.append(h, el('span', row.source, 'source-tag'));
    const [lab, cls] = STATUS[row.status] || [row.status, ''];
    const right = el('div'); right.append(el('span', lab, 'state ' + cls));
    const qi = queue.indexOf(row);
    if (qi >= 0 && queue.length > 1) right.append(el('span', `File : ${qi + 1} sur ${queue.length}`, 'queue-pos'));
    head.append(t, right);
    d.append(head, el('p', `Tâche n°${row.id} · ${jobSummary(row)}`, 'muted'));
    const mates = row.batch ? rows.filter(r => r.batch === row.batch && r.id !== row.id).map(r => `n°${r.id}`) : [];
    if (mates.length) d.append(el('p', `Lancée avec la tâche ${mates.join(', ')} (même série, plusieurs sources).`, 'muted'));
    d.append(progressNode(row));
    const actions = el('div', undefined, 'actions');
    if (['en attente', 'en cours'].includes(row.status)) { const b = el('button', 'Annuler', 'secondary'); b.type = 'button'; b.title = 'Les images déjà enregistrées sont conservées.'; b.onclick = () => jobAction('cancel', row.id); actions.append(b); }
    if (['interrompu', 'annulé'].includes(row.status)) { const b = el('button', 'Reprendre'); b.type = 'button'; b.onclick = () => jobAction('retry', row.id); actions.append(b); }
    if (row.status === 'erreur') { const b = el('button', 'Réessayer'); b.type = 'button'; b.onclick = () => jobAction('retry', row.id); actions.append(b); }
    if (row.status === 'terminé') { const l = el('a', 'Voir les livres', 'linkbtn'); l.href = seriesLink(row.url); actions.append(l); }
    if (actions.children.length) d.append(actions);
    if (row.detail) {
      const det = el('details'); det.append(el('summary', 'Détails techniques'), el('pre', row.detail));
      det.open = openDetails.has(row.id);
      det.addEventListener('toggle', () => det.open ? openDetails.add(row.id) : openDetails.delete(row.id));
      d.append(det);
    }
    area.append(d);
  }
}
export async function refreshJobs(force) {
  try {
    const rows = await api('/api/jobs');
    setText('#jobs-status', '');
    const sig = JSON.stringify(rows);
    if (sig === lastJobs && !force) return;
    const hadActive = lastRows.some(r => ['en attente', 'en cours'].includes(r.status));
    const finished = lastRows.length ? rows.filter(r => { const o = lastRows.find(x => x.id === r.id); return o && o.status !== r.status && ['terminé', 'erreur', 'interrompu'].includes(r.status); }) : [];
    const justFinished = finished.length > 0;
    for (const r of finished.filter(r => r.status !== 'interrompu')) notifyDone(r);
    lastJobs = sig; lastRows = rows;
    renderJobs(rows);
    if ((hadActive || justFinished) && app.current) refreshCurrentSeries();
  } catch (err) { setText('#jobs-status', 'Impossible d’actualiser la file : ' + err.message); }
}
setInterval(() => { if (!document.hidden) refreshJobs(false); }, 3000);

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
