import { updateSummary } from './download.js';
import { openReader } from './reader.js';
import { app, curProgress, curReadSet, previewOf, shortOf } from './state.js';
import { $, $$, el, num, plural, setText } from './util.js';

export const selected = new Set();

export const STATE_LABEL = {
  telecharge: ['Téléchargé', 'st-done'], 'en-cours': ['En cours', 'st-run'], 'en-attente': ['En attente', 'st-wait'],
  erreur: ['Erreur', 'st-err'], interrompu: ['Interrompu', 'st-err'], incertain: ['À vérifier', 'st-warn'], aucun: ['Nouveau', 'st-new'],
};
export function stateOf(n) { return (app.chapterStates[n] || { state: 'aucun' }); }

export function renderChapters() {
  const area = $('#chapters');
  area.replaceChildren();
  const frag = document.createDocumentFragment();
  for (const n of app.current.chapters) frag.append(chapterRow(n));
  area.append(frag);
  renderFilterPills(); applyFilter();
}
export function chapterRow(n) {
  const st = stateOf(n);
  const row = el('div', undefined, 'chap');
  row.dataset.n = n; row.dataset.state = st.state;
  const label = el('label');
  const input = el('input'); input.type = 'checkbox'; input.name = 'chapters'; input.value = n; input.checked = selected.has(n);
  input.addEventListener('change', () => { input.checked ? selected.add(n) : selected.delete(n); updateSummary(); });
  label.append(input, el('span', `Chapitre ${n}`));
  const prog = curProgress();
  if (prog && prog.chapter === n) label.append(el('small', `En cours · page ${prog.page + 1}`, 'chap-meta'));
  else if (curReadSet()[n]) { row.dataset.read = '1'; label.append(el('small', 'Lu', 'chap-meta')); }
  if (app.current.group && app.current.by_source[n]) {  // disponibilité par source
    const tags = el('span', undefined, 'src-tags');
    for (const src of Object.keys(app.current.by_source[n])) { const t = el('small', shortOf(src), 'src-tag'); t.title = `Disponible sur ${src}`; tags.append(t); }
    label.append(tags);
  }
  const [txt, cls] = STATE_LABEL[st.state] || ['', ''];
  if (txt) {
    const fm = st.state === 'telecharge' && st.formats && st.formats.length ? ' ' + st.formats.map(f => f.toUpperCase()).join('+') : '';
    const badge = el('small', txt + fm + (app.current.group && st.state === 'telecharge' && st.source ? ' · ' + shortOf(st.source) : ''), 'state ' + cls); if (st.note) badge.title = st.note;
    label.append(badge);
    if (st.note && st.state !== 'telecharge') label.append(el('small', st.note, 'sr'));
  }
  const tools = el('span', undefined, 'chap-tools');
  const local = st.book || st.state === 'telecharge' || st.state === 'incertain';
  const pv = previewOf(n), canPreview = !!pv;
  if (local || canPreview) {
    const b = el('button', local ? 'Lire' : 'Aperçu', 'mini'); b.type = 'button';
    b.setAttribute('aria-label', `${local ? 'Lire' : 'Aperçu du'} chapitre ${n}`);
    b.addEventListener('click', () => openReader(st.book ? { kind: 'book', name: st.book, chapter: n, url: st.owner_url } : local ? { kind: 'images', name: n, chapter: n, url: st.owner_url } : { kind: 'preview', name: n, chapter: n, url: pv ? pv.url : undefined }, b));
    tools.append(b);
  }
  if (app.current.urls && app.current.urls[n]) {
    const a = el('a', '↗', 'mini linkbtn'); a.href = app.current.urls[n]; a.target = '_blank'; a.rel = 'noopener noreferrer';
    a.title = 'Ouvrir le chapitre sur le site source'; a.setAttribute('aria-label', `Chapitre ${n} sur le site source`);
    tools.append(a);
  }
  row.append(label, tools);
  return row;
}

export function matchesState(n, mode) {
  const s = stateOf(n).state;
  if (mode === 'new') return s === 'aucun';
  if (mode === 'done') return s === 'telecharge';
  if (mode === 'check') return ['erreur', 'interrompu', 'incertain'].includes(s);
  return true;
}
export function visibleChapters() { return $$('#chapters .chap:not([hidden])').map(l => l.dataset.n); }
export function renderFilterPills() {
  if (!app.current) return;
  const counts = { all: app.current.chapters.length, new: 0, done: 0, check: 0 };
  for (const n of app.current.chapters) {
    const st = stateOf(n).state;
    if (st === 'aucun') counts.new++; else if (st === 'telecharge') counts.done++; else if (['erreur', 'interrompu', 'incertain'].includes(st)) counts.check++;
  }
  const box = $('#state-pills'); box.replaceChildren();
  for (const [k, label] of [['all', 'Tous'], ['new', 'Nouveaux'], ['done', 'Téléchargés'], ['check', 'À vérifier']]) {
    const b = el('button', undefined, 'pill'); b.type = 'button'; b.setAttribute('aria-pressed', String(app.stateFilter === k));
    b.append(label, el('span', String(counts[k]), 'pill-n'));
    b.onclick = () => { app.stateFilter = k; renderFilterPills(); applyFilter(); };
    box.append(b);
  }
  setText('#stat-total', String(counts.all)); setText('#stat-done', String(counts.done)); setText('#stat-new', String(counts.new)); setText('#stat-check', String(counts.check));
  setText('#sel-new', `Nouveaux (${counts.new})`);
}
export function applyFilter() {
  const text = $('#filter').value.trim().replace(',', '.'), mode = app.stateFilter;
  let shown = 0;
  for (const l of $$('#chapters .chap')) {
    const ok = (!text || l.dataset.n.startsWith(text) || l.dataset.n === text) && matchesState(l.dataset.n, mode);
    l.hidden = !ok; if (ok) shown++;
  }
  const none = $('#chapters .none');
  if (!shown && !none) $('#chapters').append(el('p', 'Aucun chapitre ne correspond à ce filtre.', 'muted none'));
  if (shown && none) none.remove();
  setText('#chap-count', text || mode !== 'all' ? `${shown} affichés sur ${app.current.chapters.length}` : plural(app.current.chapters.length, 'chapitre', 'chapitres'));
}
$('#filter').addEventListener('input', applyFilter);

export function syncChecks() { for (const i of $$('#chapters input')) i.checked = selected.has(i.value); updateSummary(); }
$('#sel-all').onclick = () => { visibleChapters().forEach(n => selected.add(n)); syncChecks(); };
$('#sel-none').onclick = () => { selected.clear(); syncChecks(); };
$('#sel-new').onclick = () => {
  selected.clear();
  const fresh = app.current.chapters.filter(n => stateOf(n).state === 'aucun');
  fresh.forEach(n => selected.add(n)); syncChecks();
  setText('#select-hint', fresh.length ? `${plural(fresh.length, 'nouveau chapitre sélectionné', 'nouveaux chapitres sélectionnés')}. Les chapitres « à vérifier » ne sont pas inclus.` : 'Aucun nouveau chapitre : tout est déjà téléchargé ou à vérifier.');
};

// Plages : "1-20", "1-5, 8, 12.5" (« – » accepté)
export function parseRange(text) {
  const parts = text.replace(/[–—]/g, '-').replace(/;/g, ',').split(',').map(x => x.trim()).filter(Boolean);
  if (!parts.length) throw Error('Saisissez une plage, par exemple 1-20.');
  return parts.map(p => {
    const m = p.replace(/\s+/g, '').match(/^(\d+(?:[.,]\d+)?)(?:-(\d+(?:[.,]\d+)?))?$/);
    if (!m) throw Error(`« ${p} » n’est pas valide. Exemples : 1-20 ou 5, 8, 12.5`);
    const a = num(m[1].replace(',', '.')), b = m[2] ? num(m[2].replace(',', '.')) : a;
    if (b < a) throw Error(`La plage ${p} est à l’envers.`);
    return [a, b];
  });
}
export function applyRange() {
  try {
    const ranges = parseRange($('#range').value);
    const hit = app.current.chapters.filter(n => ranges.some(([a, b]) => num(n) >= a && num(n) <= b));
    if (!hit.length) { setText('#select-hint', 'Aucun chapitre disponible dans cette plage.'); return; }
    hit.forEach(n => selected.add(n)); syncChecks();
    setText('#select-hint', `${plural(hit.length, 'chapitre ajouté', 'chapitres ajoutés')} à la sélection.`);
  } catch (e) { setText('#select-hint', e.message); }
}
$('#range-apply').onclick = applyRange;
$('#range').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); applyRange(); } });

export function updateStates() {
  for (const l of $$('#chapters .chap')) l.replaceWith(chapterRow(l.dataset.n));
  renderFilterPills(); applyFilter();
}
