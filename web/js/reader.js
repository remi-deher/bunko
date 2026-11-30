import { api } from './api.js';
import { stateOf, updateStates } from './chapters.js';
import { updateResumeBtn } from './series.js';
import { app, previewOf } from './state.js';
import { S, flushProgress, queueProgress, setSetting } from './store.js';
import { $, el, setText } from './util.js';

export function saveProgress() {
  if (!reader.req || !app.current) return;
  const r = reader.req, rec = { kind: r.kind, name: r.name, chapter: r.chapter || null, title: r.title || null, page: reader.page || 0 };
  const url = r.url || app.current.url;  // fiche qui détient le fichier lu (fiche unifiée : l’une des deux sources)
  S.progress[url] = { ...rec, ts: Date.now() };
  if (r.chapter) (S.read[url] = S.read[url] || {})[r.chapter] = 1;
  queueProgress({ url, ...rec });
}

export const reader = { dlg: $('#reader'), info: null, req: null, page: 0, opener: null };
export const rq = (path, req, extra) => `/api/reader/${path}?` + new URLSearchParams({ url: req.url || app.current.url, kind: req.kind, name: req.name, ...extra });

export async function openReader(req, opener) {
  reader.opener = opener || null; reader.req = req; reader.page = req.page || 0;
  if (!reader.dlg.open) reader.dlg.showModal();
  $('#reader-body').replaceChildren();
  setText('#reader-note', 'Chargement…'); $('#reader-pager').hidden = true;
  const chap = req.chapter;
  setText('#reader-title', req.title || (chap ? `${app.current.title} · chapitre ${chap}` : app.current.title));
  setText('#reader-sub', { book: 'Livre téléchargé', images: 'Images enregistrées', preview: 'Aperçu en ligne (non téléchargé)' }[req.kind]);
  const a = $('#rd-source'); const src = chap && app.current.urls && app.current.urls[chap];
  a.hidden = !src; if (src) a.href = src;
  const idx = chap ? app.current.chapters.indexOf(chap) : -1;
  for (const [id, d] of [['#rd-prev', -1], ['#rd-next', 1]]) {
    const b = $(id), n = idx >= 0 && req.kind !== 'book' ? app.current.chapters[idx + d] : null;
    b.hidden = idx < 0 || req.kind === 'book'; b.disabled = !n;
    b.onclick = () => n && openReader(nextRequest(n, req.kind), b);
  }
  try {
    const info = await api(rq('info', req));
    if (reader.req !== req) return;
    reader.info = info;
    if (info.source_url && !src) { a.href = info.source_url; a.hidden = false; }
    const jump = $('#rd-jump'); jump.replaceChildren(); jump.hidden = !(info.bookmarks && info.bookmarks.length > 1);
    for (const m of info.bookmarks || []) jump.append(new Option(m.title, m.page));
    $('#rd-mode').value = info.rtl ? 'page-rtl' : S.settings.mode || 'scroll';
    setText('#reader-note', info.partial ? 'Images enregistrées : le chapitre peut être incomplet si le téléchargement a été interrompu.' : '');
    renderReader();
    saveProgress(); updateResumeBtn();
    $('#reader-body').focus({ preventScroll: true });
  } catch (err) {
    setText('#reader-note', '');
    const box = el('p', 'Lecture impossible : ' + err.message, 'alert'); box.setAttribute('role', 'alert');
    $('#reader-body').replaceChildren(box);
  }
}
export function nextRequest(n, kind) {
  const req = { kind, name: n, chapter: n };
  if (app.current.group) req.url = kind === 'preview' ? (previewOf(n) || {}).url : stateOf(n).owner_url;
  return req;
}
export function pageSrc(i) { return rq('page', reader.req, { i }); }
export function renderReader() {
  const info = reader.info, body = $('#reader-body'), mode = $('#rd-mode').value;
  body.replaceChildren(); body.className = 'reader-body';
  if (!info.pages) {
    if (info.pdf) { const f = el('iframe'); f.src = info.pdf; f.title = 'Lecteur PDF'; f.className = 'reader-pdf'; body.append(f); $('#reader-pager').hidden = true; setText('#reader-note', 'Ce livre existe seulement en PDF : lecteur du navigateur.'); return; }
    body.append(el('p', 'Aucune page à afficher.', 'muted')); return;
  }
  if (mode === 'scroll') {
    $('#reader-pager').hidden = true; body.classList.add('scroll');
    const target = reader.page || 0, eager = [];
    for (let i = 0; i < info.pages; i++) {
      const img = new Image(); img.loading = i <= target + 1 ? 'eager' : 'lazy'; img.alt = `Page ${i + 1} sur ${info.pages}`; img.dataset.i = i; img.src = pageSrc(i);
      img.addEventListener('error', () => { img.replaceWith(Object.assign(el('p', `Page ${i + 1} : image indisponible.`, 'alert'), {})); });
      if (i <= target) eager.push(new Promise(r => { img.addEventListener('load', r); img.addEventListener('error', r); }));
      body.append(img);
    }
    body.scrollTop = 0;
    if (target > 0) Promise.all(eager).then(() => { if (reader.info === info) { const t = body.querySelector(`img[data-i="${target}"]`); if (t) t.scrollIntoView(); } });
  } else {
    body.classList.add('paged'); if (mode === 'page-rtl') body.classList.add('rtl');
    $('#reader-pager').hidden = false; showPage(Math.min(reader.page || 0, info.pages - 1));
  }
}
export function showPage(i) {
  const info = reader.info; if (!info) return;
  reader.page = Math.max(0, Math.min(info.pages - 1, i));
  const body = $('#reader-body'); body.replaceChildren();
  const img = new Image(); img.alt = `Page ${reader.page + 1} sur ${info.pages}`; img.src = pageSrc(reader.page);
  img.addEventListener('error', () => { img.replaceWith(el('p', 'Image indisponible.', 'alert')); });
  body.append(img); body.scrollTop = 0;
  if (reader.page + 1 < info.pages) new Image().src = pageSrc(reader.page + 1);
  setText('#pg-count', `Page ${reader.page + 1} / ${info.pages}`);
  saveProgress();
  $('#pg-prev').disabled = reader.page === 0; $('#pg-next').disabled = reader.page === info.pages - 1;
}
export function step(d) { const rtl = $('#rd-mode').value === 'page-rtl'; showPage(reader.page + (rtl ? -d : d)); }
$('#pg-prev').onclick = () => showPage(reader.page - 1); $('#pg-next').onclick = () => showPage(reader.page + 1);
$('#rd-mode').addEventListener('change', () => { setSetting('mode', $('#rd-mode').value); renderReader(); });
$('#rd-jump').addEventListener('change', e => {
  const p = Number(e.target.value);
  if ($('#rd-mode').value === 'scroll') { const img = $(`#reader-body img[data-i="${p}"]`); img && img.scrollIntoView(); } else showPage(p);
});
$('#reader-close').onclick = () => reader.dlg.close();
reader.dlg.addEventListener('close', () => {
  flushProgress();
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  const chap = reader.req && reader.req.chapter, op = reader.opener;
  reader.req = null; $('#reader-body').replaceChildren();
  if (app.current) { updateResumeBtn(); updateStates(); }
  const target = op && op.isConnected ? op : (chap ? $(`#chapters .chap[data-n="${chap}"] .mini`) : null);
  if (target) target.focus();
});
export function chapterNav(d) { const b = $(d < 0 ? '#rd-prev' : '#rd-next'); if (!b.hidden && !b.disabled) b.click(); }
export function toggleFull() {
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  else if (reader.dlg.requestFullscreen) reader.dlg.requestFullscreen().catch(() => {});
}
$('#rd-full').onclick = toggleFull;
reader.dlg.addEventListener('keydown', e => {
  if (/^(SELECT|INPUT|TEXTAREA)$/.test(e.target.tagName) || e.ctrlKey || e.metaKey || e.altKey) return;
  const paged = !$('#reader-pager').hidden, k = e.key;
  if (paged && k === 'ArrowRight') step(1);
  else if (paged && k === 'ArrowLeft') step(-1);
  else if (paged && k === ' ' && e.target.tagName !== 'BUTTON') showPage(reader.page + (e.shiftKey ? -1 : 1));
  else if (paged && k === 'Home') showPage(0);
  else if (paged && k === 'End') showPage(reader.info.pages - 1);
  else if (k === 'n' || k === 'N') chapterNav(1);
  else if (k === 'p' || k === 'P') chapterNav(-1);
  else if (k === 'f' || k === 'F') toggleFull();
  else return;
  e.preventDefault();
});
// Défilement : mémoriser la page visible ; mode page : balayage tactile
let scrollTick = false;
$('#reader-body').addEventListener('scroll', () => {
  const b = $('#reader-body'); if (scrollTick || !b.classList.contains('scroll')) return;
  scrollTick = true;
  requestAnimationFrame(() => {
    scrollTick = false;
    const top = b.getBoundingClientRect().top; let idx = 0;
    for (const img of b.querySelectorAll('img[data-i]')) { idx = Number(img.dataset.i); if (img.getBoundingClientRect().bottom > top + 10) break; }
    if (idx !== reader.page) { reader.page = idx; saveProgress(); }
  });
});
let touchX = null;
$('#reader-body').addEventListener('touchstart', e => { touchX = e.touches.length === 1 ? e.touches[0].clientX : null; }, { passive: true });
$('#reader-body').addEventListener('touchend', e => {
  if (touchX === null || $('#reader-pager').hidden) return;
  const dx = e.changedTouches[0].clientX - touchX; touchX = null;
  if (Math.abs(dx) > 60) step(dx < 0 ? 1 : -1);
}, { passive: true });
