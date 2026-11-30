import { api, post, put } from './api.js';
import { ask } from './components.js';
import { followLabel, followSummary, quietValue, splitQuiet } from './logic.js';
import { app, emit, on } from './state.js';
import { $, el, plural, setText } from './util.js';

/* ---------- Suivi automatique : bouton de la fiche et panneau de réglages de la bibliothèque ---------- */

const nowSec = () => Date.now() / 1000;
// Fiches concernées par la fiche affichée : les membres d'un groupe, ou la série seule.
const rowsOf = cur => cur.group ? cur.members : [cur];

export function renderFollow() {
  const cur = app.current, btn = $('#follow-btn');
  if (!cur) return;
  const rows = rowsOf(cur), on = rows.length && rows.every(r => r.follow);
  btn.setAttribute('aria-pressed', String(on));
  btn.textContent = on ? '🔔 Suivie' : '🔔 Suivre';
  btn.title = on ? 'Ne plus suivre cette série' : 'Vérifier automatiquement les nouveaux chapitres';
  setText('#follow-status', followLabel(rows, nowSec()));
  $('#auto-row').hidden = !on;
  $('#auto-dl').checked = on && rows.every(r => r.auto_download);
}

$('#follow-btn').onclick = async () => {
  const cur = app.current, btn = $('#follow-btn');
  if (!cur) return;
  const rows = rowsOf(cur), want = !rows.every(r => r.follow);
  btn.disabled = true;
  try {
    for (const r of rows) {
      const d = await put('/api/series/follow', { url: r.url, follow: want });
      r.follow = d.follow; r.auto_download = d.auto_download;
    }
  } catch (err) { setText('#follow-status', 'Impossible de modifier le suivi : ' + err.message); btn.disabled = false; return; }
  btn.disabled = false;
  app.libLoadedAt = 0;
  renderFollow();
};

$('#auto-dl').onchange = async () => {
  const cur = app.current, box = $('#auto-dl'), want = box.checked;
  if (!cur) return;
  if (want) {
    const r = await ask({
      title: 'Télécharger automatiquement ?',
      text: 'Les nouveaux chapitres seront téléchargés sans confirmation, avec vos derniers réglages (format, lecture, regroupement), dans la limite fixée dans le panneau « Suivi automatique » (20 par défaut) par actualisation. Vous les retrouverez dans Téléchargements.',
      ok: 'Activer',
    });
    if (!r.ok) { box.checked = false; return; }
  }
  box.disabled = true;
  try {
    for (const r of rowsOf(cur)) { const d = await put('/api/series/follow', { url: r.url, follow: true, auto_download: want }); r.follow = d.follow; r.auto_download = d.auto_download; }
  } catch (err) { setText('#follow-status', 'Impossible de modifier le téléchargement automatique : ' + err.message); }
  box.disabled = false;
  renderFollow();
};

/* ---------- Panneau de la bibliothèque ---------- */

const hours = n => `${n} h`;
const INTERVALS = [[1, 'Toutes les heures'], [3, 'Toutes les 3 heures'], [6, 'Toutes les 6 heures'], [12, 'Toutes les 12 heures'], [24, 'Tous les jours'], [48, 'Tous les 2 jours'], [168, 'Toutes les semaines']];

function buildOptions() {
  const sel = $('#follow-interval');
  if (sel.options.length) return;
  for (const [h, label] of INTERVALS) sel.append(new Option(label, String(h)));
  for (const id of ['#follow-quiet-from', '#follow-quiet-to']) {
    const s = $(id);
    if (id.endsWith('from')) s.append(new Option('Jamais', ''));
    for (let h = 0; h < 24; h++) s.append(new Option(hours(h), String(h)));
  }
}

function renderAlerts(list) {
  const box = $('#follow-alerts');
  box.hidden = !list.length;
  box.replaceChildren(...list.map(x => { const li = el('li'); li.append(el('b', x.title), el('span', x.alert)); return li; }));
  if (list.length) $('#follow-panel').open = true;
}

let loaded = 0;
export async function loadFollowPanel() {
  const panel = $('#follow-panel');
  panel.hidden = !app.libRows.length;
  if (panel.hidden) return;
  const token = ++loaded;
  try {
    const st = await api('/api/follow');
    if (token !== loaded) return;
    buildOptions();
    const s = st.settings, q = splitQuiet(s.quiet);
    $('#follow-enabled').checked = s.enabled;
    const interval = $('#follow-interval');
    if (![...interval.options].some(o => Number(o.value) === s.interval_hours)) interval.append(new Option(`Toutes les ${s.interval_hours} h`, String(s.interval_hours)));
    interval.value = String(s.interval_hours);
    $('#follow-quiet-from').value = q ? String(q[0]) : '';
    $('#follow-quiet-to').value = q ? String(q[1]) : '';
    $('#follow-quiet-to').disabled = !q;
    $('#follow-run').disabled = !s.enabled || !st.series.length;
    if (document.activeElement !== $('#follow-max')) $('#follow-max').value = String(s.max_chapters);
    renderAlerts(st.series.filter(x => x.alert));
    setText('#follow-summary', followSummary(st, nowSec()));
  } catch (err) { setText('#follow-summary', 'Indisponible : ' + err.message); }
}

async function save(patch) {
  try { await put('/api/follow/settings', patch); setText('#follow-msg', ''); }
  catch (err) { setText('#follow-msg', 'Réglage refusé : ' + err.message); }
  loadFollowPanel();
}
$('#follow-enabled').onchange = () => save({ enabled: $('#follow-enabled').checked });
$('#follow-interval').onchange = () => save({ interval_hours: Number($('#follow-interval').value) });
function saveQuiet() {
  const from = $('#follow-quiet-from').value;
  if (from !== '' && $('#follow-quiet-to').value === '') $('#follow-quiet-to').value = String((Number(from) + 8) % 24);
  save({ quiet: quietValue(from, $('#follow-quiet-to').value) });
}
$('#follow-quiet-from').onchange = saveQuiet;
$('#follow-quiet-to').onchange = saveQuiet;
$('#follow-max').onchange = () => {
  const v = Number($('#follow-max').value);
  if (!Number.isInteger(v) || v < 1 || v > 200) { setText('#follow-msg', 'La limite doit être un nombre entier entre 1 et 200.'); loadFollowPanel(); return; }
  save({ max_chapters: v });
};
$('#follow-run').onclick = async () => {
  $('#follow-run').disabled = true;
  try {
    const st = await post('/api/follow/run');
    setText('#follow-msg', `Vérification lancée : ${plural(st.series.length, 'série', 'séries')}, une à la fois (les nouveaux chapitres apparaîtront ici).`);
  } catch (err) { setText('#follow-msg', 'Impossible de lancer la vérification : ' + err.message); }
  loadFollowPanel();
};

on('sse:follow-note', d => { setText('#follow-msg', `${d.title} : ${d.message}`); loadFollowPanel(); });

/* ---------- Nouveaux chapitres détectés par le suivi ---------- */

on('sse:new-chapters', d => {
  app.libLoadedAt = 0;
  emit('series:refresh');
  const n = d.chapters.length, text = `${d.title} : ${plural(n, 'nouveau chapitre', 'nouveaux chapitres')} (${d.chapters.length > 3 ? d.chapters.slice(0, 3).join(', ') + '…' : d.chapters.join(', ')})`;
  setText('#follow-msg', text);
  if (document.hidden && 'Notification' in window && Notification.permission === 'granted') {
    try { new Notification('Nouveaux chapitres', { body: text }); } catch { /* notification refusée */ }
  }
});
