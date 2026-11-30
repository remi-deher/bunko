import { api } from './api.js';
import { renderBooks } from './books.js';
import { renderChapters, selected, syncChecks, updateStates } from './chapters.js';
import { coverEl } from './components.js';
import { applyPrefs, renderPrefSource, updateSummary } from './download.js';
import { renderFollow } from './follow.js';
import { showOtherSource } from './groups.js';
import { renderSeriesLibrary } from './libraries.js';
import { openReader } from './reader.js';
import { cancelRefresh, countdown, failText, runRefresh } from './refresh.js';
import { setPageTitle } from './shell.js';
import { app, curProgress, curReadSet, detailPath, on, sameSeries } from './state.js';
import { S, markSeen } from './store.js';
import { $, el, fmtDate, num, plural, setText } from './util.js';

/* ---------- Fiche série ---------- */

let loadToken = 0;

export async function openSeries(url) {
  if (app.current && !app.current.group && app.current.url === url && !$('#serie-body').hidden) { if (app.pendingResume === url) { app.pendingResume = null; resumeReading(); } setPageTitle(`${app.current.title} — Bunko`); return; }
  const token = ++loadToken;
  app.current = null; selected.clear(); app.stateFilter = 'all'; app.freshList = []; $('#redo').checked = false; $('#filter').value = '';
  $('#serie-body').hidden = true;
  const box = $('#serie-state'); box.replaceChildren();
  setText('#serie-state', 'Chargement de la fiche…');
  try {
    let data;
    try { data = await api('/api/series/detail?' + new URLSearchParams({ url })); } catch (e) { data = null; }
    if (!data || !data.chapters.length) data = await fetchChapters(url, token);
    if (!data || token !== loadToken) return;
    app.pendingTitle = null;
    showSeries(data);
  } catch (err) { if (token === loadToken) showLoadError(url, err.message, 0); }
}
export async function openGroup(id) {
  if (app.current && app.current.group && app.current.id === id && !$('#serie-body').hidden) {
    if (app.pendingResume === app.current.url) { app.pendingResume = null; resumeReading(); }
    setPageTitle(`${app.current.title} — Bunko`); return;
  }
  const token = ++loadToken;
  app.current = null; selected.clear(); app.stateFilter = 'all'; app.freshList = []; $('#redo').checked = false; $('#filter').value = '';
  $('#serie-body').hidden = true;
  $('#serie-state').replaceChildren(); setText('#serie-state', 'Chargement de la fiche…');
  try {
    const data = await api('/api/group/detail?' + new URLSearchParams({ id }));
    if (token !== loadToken) return;
    showSeries(data);
  } catch (err) {
    if (token !== loadToken) return;
    const box = $('#serie-state'); box.replaceChildren();
    const p = el('p', 'Impossible de charger cette fiche : ' + err.message, 'alert'); p.setAttribute('role', 'alert');
    const back = el('a', '← Bibliothèque', 'linkbtn'); back.href = '#/bibliotheque';
    box.append(p, back);
  }
}
// Première récupération des chapitres : progression, annulation, réessai espacé.
export async function fetchChapters(url, token) {
  const box = $('#serie-state'); box.replaceChildren();
  const msg = el('p', 'Ouverture de la série…'); const cancel = el('button', 'Annuler l’attente', 'secondary'); cancel.type = 'button';
  const live = el('p', undefined, 'sr'); live.setAttribute('role', 'status');
  cancel.onclick = async () => { cancel.disabled = true; await cancelRefresh(); showLoadError(url, 'Attente annulée. Rien n’a été modifié.', 0, true); };
  box.append(msg, cancel, live);
  let phase = '';
  const st = await runRefresh(url, app.pendingTitle, { update: s => { msg.textContent = s.message; if (s.phase !== phase) { phase = s.phase; live.textContent = s.message; } } });
  if (token !== loadToken || st.superseded) return null;
  if (st.status === 'done') return api('/api/series/detail?' + new URLSearchParams({ url }));
  if (st.status === 'error') showLoadError(url, failText(st), st.retry_after);
  return null;
}
export function showLoadError(url, text, wait, cancelled) {
  const box = $('#serie-state'); box.replaceChildren();
  const p = el('p', (cancelled ? '' : 'Impossible de charger cette série : ') + text, cancelled ? 'status' : 'alert'); if (!cancelled) p.setAttribute('role', 'alert');
  const retry = el('button', 'Réessayer', 'secondary'); retry.type = 'button';
  retry.addEventListener('click', () => { app.current = null; openSeries(url); });
  box.append(p, retry); countdown(retry, 'Réessayer', wait);
  const site = el('a', 'Voir sur le site ↗', 'linkbtn'); site.href = url; site.target = '_blank'; site.rel = 'noopener noreferrer'; box.append(' ', site);
}

export function showSeries(data) {
  app.current = data; app.chapterStates = data.states || {};
  $('#serie-state').replaceChildren();
  $('#serie-body').hidden = false;
  setText('#serie-title', data.title);
  setPageTitle(`${data.title} — Bunko`);
  const fresh = [];
  for (const m of data.group ? data.members : [{ url: data.url, chapter_list: data.chapters }]) {
    const prev = S.seen[m.url], diff = prev === undefined ? 0 : m.chapter_list.length - prev;
    if (diff > 0 && diff < m.chapter_list.length) fresh.push(...m.chapter_list.slice(-diff));
    markSeen(m.url, m.chapter_list.length);
  }
  app.freshList = [...new Set(fresh)].sort((a, b) => num(a) - num(b));
  setText('#serie-source', data.source);
  setText('#fact-updated', data.updated ? `Liste mise à jour le ${fmtDate(data.updated)}` : 'Liste non actualisée');
  $('#cover').replaceWith(Object.assign(coverEl(data, true), { id: 'cover' }));
  $('#site-link').href = data.url;
  applyPrefs(data.url);
  renderPrefSource(); renderChapters(); renderBooks(data.books); updateSummary(); updateResumeBtn(); renderFresh(); showOtherSource(data); renderFollow(); renderSeriesLibrary();
  if (app.pendingResume === data.url) { app.pendingResume = null; resumeReading(); }
}

export function updateResumeBtn() {
  const prog = app.current && curProgress(), b = $('#resume-btn');
  b.hidden = !prog;
  if (prog) b.textContent = prog.chapter ? `▶ Reprendre · chapitre ${prog.chapter}` : '▶ Reprendre la lecture';
  updateReadProgress(prog);
}
export function updateReadProgress(prog) {
  const box = $('#read-progress');
  if (!app.current) { box.hidden = true; return; }
  const rs = curReadSet(), total = app.current.chapters.length, read = app.current.chapters.filter(n => rs[n]).length;
  box.hidden = !prog && !read;
  if (box.hidden) return;
  setText('#rp-label', prog ? (prog.chapter ? `Votre lecture · chapitre ${prog.chapter}, page ${prog.page + 1}` : 'Votre lecture · livre') : 'Votre lecture');
  setText('#rp-count', `${read} ${read > 1 ? 'lus' : 'lu'} sur ${total}`);
  $('#rp-bar').setAttribute('aria-valuemax', total); $('#rp-bar').setAttribute('aria-valuenow', read);
  $('#rp-fill').style.width = (total ? Math.round(read / total * 100) : 0) + '%';
}
// Chapitres ajoutés depuis la dernière visite : proposition de sélection en un clic
export function renderFresh() {
  const box = $('#fresh-notice'); box.hidden = !app.freshList.length;
  if (!app.freshList.length) return;
  const a = app.freshList[0], z = app.freshList[app.freshList.length - 1];
  setText('#fresh-text', `${plural(app.freshList.length, 'chapitre ajouté', 'chapitres ajoutés')} depuis votre dernière visite (${a === z ? a : a + ' à ' + z}).`);
  setText('#fresh-select', a === z ? `Sélectionner ${a}` : `Sélectionner ${a} à ${z}`);
}
$('#fresh-select').onclick = () => {
  selected.clear(); app.freshList.forEach(n => selected.add(n)); app.freshList = [];
  syncChecks(); renderFresh(); setText('#select-hint', 'Chapitres ajoutés sélectionnés.');
};
export function resumeReading() {
  const prog = app.current && curProgress(); if (!prog) return;
  openReader({ kind: prog.kind, name: prog.name, chapter: prog.chapter, title: prog.title || undefined, page: prog.page, url: prog.url }, $('#resume-btn'));
}
$('#resume-btn').onclick = resumeReading;


export async function refreshCurrentSeries() {
  if (!app.current) return;
  try { const d = await api(detailPath(app.current)); if (app.current && sameSeries(app.current, d)) { app.current = d; app.chapterStates = d.states; updateStates(); renderBooks(d.books); updateSummary(); renderFollow(); } } catch { /* silencieux : sera retenté */ }
}
on('reader:progress', updateResumeBtn);
on('reader:closed', () => { if (app.current) updateResumeBtn(); });
on('series:show', showSeries);
on('series:refresh', refreshCurrentSeries);
