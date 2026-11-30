import { api, post, quiet } from './api.js';
import { ensureLibrary } from './library.js';
import { app, groupLink, seriesLink } from './state.js';
import { $, el, plural, setText, titleKey } from './util.js';

/* ---------- Recherche : une requête par source, résultats regroupés par titre ---------- */
let searchSeq = 0, lastQuery = '', lastWarm = 0;
// Un navigateur de source met ~8 s à démarrer : on le prépare dès que l’utilisateur arrive sur la page.
export function warmSearch() { if (Date.now() - lastWarm < 120000) return; lastWarm = Date.now(); quiet(post('/api/search/warmup')); }
$('#query').addEventListener('focus', warmSearch);


$('#search-form').addEventListener('submit', e => {
  e.preventDefault();
  const q = $('#query').value.trim(), key = q.toLowerCase(), seq = ++searchSeq;
  const fresh = key === lastQuery;  // même requête relancée : on contourne la mémoire courte
  lastQuery = key; warmSearch();
  const chips = $('#search-sources'); chips.replaceChildren();
  const search = { q, state: {}, errors: {}, groups: new Map(), chips: {} };
  for (const [id, name] of app.searchSources) { const chip = el('span', `${name} : recherche…`, 'chip'); chips.append(chip); search.chips[id] = chip; }
  setText('#search-status', 'Recherche en cours…');
  renderResults(search);
  ensureLibrary().then(() => { if (seq === searchSeq) renderResults(search); });  // repère les séries déjà en bibliothèque ou groupées
  for (const [id, name] of app.searchSources) {
    const params = { q, ...(fresh ? { fresh: 'true' } : {}) };
    api(`/api/search/${id}?` + new URLSearchParams(params))
      .catch(err => ({ name, ok: false, count: 0, results: [], error: err.message }))
      .then(d => { if (seq === searchSeq) applySource(search, id, d); });  // sinon : une recherche plus récente a pris la place
  }
});

export function applySource(search, id, d) {
  const sec = d.ms === undefined ? '' : d.cached ? ' · instantané' : ` · ${(d.ms / 1000).toFixed(1).replace('.', ',')} s`;
  const chip = search.chips[id];
  chip.className = 'chip ' + (d.ok ? 'ok' : 'ko');
  chip.textContent = d.ok ? `${d.name} : ${plural(d.count, 'résultat', 'résultats')}${sec}` : `${d.name} : indisponible`;
  search.state[id] = d.ok ? 'ok' : 'ko'; search.errors[id] = d.error;
  if (d.ok) for (const item of d.results) {
    const key = titleKey(item.title); if (!key) continue;
    let g = search.groups.get(key);
    if (!g) { g = { title: item.title, items: [] }; search.groups.set(key, g); }
    if (!g.items.some(x => x.url === item.url)) g.items.push(item);
  }
  renderResults(search);
}

export const groupSources = g => [...new Set(g.items.map(i => i.source))];
export function renderResults(search) {
  const area = $('#results'); area.replaceChildren();
  const done = app.searchSources.every(([id]) => search.state[id]);
  area.setAttribute('aria-busy', String(!done));
  for (const [id, name] of app.searchSources) if (search.state[id] === 'ko') {
    const box = el('p', `${name} n’a pas répondu : ${search.errors[id] || 'erreur inconnue'}. Ce n’est pas une absence de résultat ; réessayez plus tard.`, 'alert');
    box.setAttribute('role', 'alert'); area.append(box);
  }
  const qk = titleKey(search.q), groups = [...search.groups.values()];
  const multi = g => groupSources(g).length > 1;
  // Séries présentes sur plusieurs sources d’abord, puis titres commençant par la recherche, puis ordre alphabétique.
  groups.sort((a, b) => (multi(b) - multi(a))
    || (titleKey(b.title).startsWith(qk) - titleKey(a.title).startsWith(qk))
    || a.title.localeCompare(b.title, 'fr', { sensitivity: 'base' }));
  const list = el('div', undefined, 'result-list');
  for (const g of groups) {
    const sources = groupSources(g), both = sources.length > 1;
    const row = el('div', undefined, 'result' + (both ? ' both' : ''));
    const label = el('div', undefined, 'result-main'); label.append(el('strong', g.title));
    const tags = el('div', undefined, 'result-tags');
    for (const src of sources) tags.append(el('span', src, 'source-tag'));
    if (both) tags.append(el('span', 'Sur plusieurs sources', 'both-tag'));
    const inLib = g.items.map(i => app.libRows.find(r => r.url === i.url));
    const groupIds = new Set(inLib.map(r => r && r.group_id).filter(Boolean));
    if (inLib.some(Boolean)) tags.append(el('span', groupIds.size ? 'Groupée dans votre bibliothèque' : 'Dans votre bibliothèque', 'both-tag'));
    label.append(tags);
    const actions = el('div', undefined, 'result-actions');
    if (groupIds.size === 1 && inLib.every(r => r && r.group_id)) {  // toutes les fiches du résultat sont dans le même groupe : une seule entrée
      const a = el('a', 'Ouvrir la fiche unifiée', 'linkbtn'); a.href = groupLink([...groupIds][0]);
      a.setAttribute('aria-label', `Ouvrir la fiche unifiée de ${g.title}`);
      actions.append(a);
    } else g.items.forEach((item, i) => {
      const grouped = inLib[i] && inLib[i].group_id;
      const label2 = grouped ? `${item.source} (fiche unifiée)` : both ? `Ouvrir sur ${item.source}` : 'Ouvrir la fiche';
      const a = el('a', label2, 'linkbtn'); a.href = grouped ? groupLink(grouped) : seriesLink(item.url);
      a.setAttribute('aria-label', `Ouvrir la fiche de ${item.title} (${item.source})`);
      a.addEventListener('click', () => { app.pendingTitle = item.title; });
      actions.append(a);
    });
    row.append(label, actions); list.append(row);
  }
  if (list.children.length) area.append(list);
  if (!done) {
    const waiting = app.searchSources.filter(([id]) => !search.state[id]).map(([, n]) => n).join(' et ');
    area.append(el('p', `${waiting} : recherche en cours…`, 'muted'));
  } else if (!groups.length && !app.searchSources.some(([id]) => search.state[id] === 'ko')) {
    area.append(el('p', `Aucun résultat pour « ${search.q} ».`, 'muted'));
  }
  const failed = app.searchSources.filter(([id]) => search.state[id] === 'ko').length, nBoth = groups.filter(multi).length;
  setText('#search-status', (done ? '' : 'Recherche en cours… ') + plural(groups.length, 'série', 'séries')
    + (nBoth ? ` · ${nBoth} sur plusieurs sources` : '') + (failed ? ` ; ${plural(failed, 'source n’a', 'sources n’ont')} pas répondu` : '') + '.');
}

$('#url-form').addEventListener('submit', e => {
  e.preventDefault();
  const v = $('#url').value.trim();
  try { const u = new URL(v); if (!/^https?:$/.test(u.protocol)) throw 0; } catch { setText('#url-status', 'Ce lien n’est pas une adresse valide.'); return; }
  setText('#url-status', ''); app.pendingTitle = null;
  location.hash = seriesLink(v);
});
