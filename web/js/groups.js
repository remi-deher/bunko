import { api, post } from './api.js';
import { ask } from './components.js';
import { reloadLibrary, twinOf } from './library.js';
import { go } from './router.js';
import { app, groupLink, seriesLink } from './state.js';
import { $, el, plural, titleKey } from './util.js';

/* ---------- Groupes : relier les fiches d’une même série (rien n’est fusionné ni supprimé) ---------- */

export async function afterGroupChange() {
  await reloadLibrary();
  if (app.current && !app.current.group && !$('#view-serie').hidden) {
    const d = await api('/api/series/detail?' + new URLSearchParams({ url: app.current.url }));
    app.current = d; showOtherSource(d);
  } else if (app.current && app.current.group && !$('#view-serie').hidden) { app.current = null; go(); }  // fiche unifiée : recharge les membres
}
export async function linkSeries(row, preselect, open) {
  const cands = app.libRows.filter(r => r.source !== row.source && !r.group_id && r.url !== row.url);
  if (!cands.length) return;
  const r = await ask({
    title: 'Rassembler les fiches',
    text: `« ${row.title} » (${row.source}) sera relié à une fiche d’une autre source. Les fichiers, la progression et les tâches ne sont pas modifiés ; vous pourrez dissocier à tout moment.`,
    ok: 'Rassembler', label: 'Fiche à relier', selected: preselect && preselect.url,
    options: cands.map(c => ({ value: c.url, label: `${c.title} (${c.source}) · ${plural(c.chapters.length, 'chapitre', 'chapitres')}` })),
  });
  if (!r.ok) return;
  try {
    const g = await post('/api/groups', { urls: [row.url, r.value] });
    if (open) { await reloadLibrary(); location.hash = groupLink(g.id); } else await afterGroupChange();
  }
  catch (err) { await ask({ title: 'Impossible de rassembler', text: err.message, ok: 'Fermer', info: true }); }
}
// Fiches non groupées d’une source absente du groupe.
export const addCandidates = g => app.libRows.filter(r => !r.group_id && !g.members.some(m => m.source === r.source));
export async function addToGroup(g) {
  const cands = addCandidates(g);
  if (!cands.length) return;
  const r = await ask({
    title: 'Ajouter une fiche au groupe', text: `Une fiche d’une autre source sera reliée à « ${g.title} ». Les fichiers, la progression et les tâches ne sont pas modifiés.`,
    ok: 'Ajouter', label: 'Fiche à ajouter', selected: (cands.find(c => titleKey(c.title) === titleKey(g.title)) || {}).url,
    options: cands.map(c => ({ value: c.url, label: `${c.title} (${c.source}) · ${plural(c.chapters.length, 'chapitre', 'chapitres')}` })),
  });
  if (!r.ok) return;
  try { await post(`/api/groups/${g.id}/members`, { url: r.value }); await afterGroupChange(); }
  catch (err) { await ask({ title: 'Impossible d’ajouter', text: err.message, ok: 'Fermer', info: true }); }
}
export async function removeMember(g, m) {
  const r = await ask({ title: 'Retirer cette fiche ?', text: `La fiche ${m.source} quitte le groupe et redevient indépendante. Aucun fichier, aucune progression et aucune tâche n’est supprimé.`, ok: 'Retirer' });
  if (!r.ok) return;
  try { await api(`/api/groups/${g.id}/members?` + new URLSearchParams({ url: m.url }), { method: 'DELETE' }); await afterGroupChange(); }
  catch (err) { await ask({ title: 'Impossible de retirer', text: err.message, ok: 'Fermer', info: true }); }
}
export async function unlinkSeries(row) {
  const r = await ask({ title: 'Dissocier les fiches ?', text: 'Les fiches redeviennent indépendantes. Aucun fichier, aucune progression et aucune tâche n’est supprimé.', ok: 'Dissocier' });
  if (!r.ok) return;
  try {
    await api('/api/groups/' + row.group_id, { method: 'DELETE' });
    if (app.current && app.current.group && app.current.id === row.group_id) { await reloadLibrary(); location.hash = seriesLink(app.current.url); }  // retour à la fiche de la source préférée
    else await afterGroupChange();
  }
  catch (err) { await ask({ title: 'Impossible de dissocier', text: err.message, ok: 'Fermer', info: true }); }
}
// Fiche : lien vers la fiche liée, ou proposition de rassembler / de chercher sur l’autre source.
export async function showOtherSource(data) {
  const link = $('#other-source'), join = $('#link-btn'), unlink = $('#unlink-btn');
  link.hidden = join.hidden = unlink.hidden = true; link.onclick = null;
  const box = $('#members'); box.replaceChildren();
  if (data.group) {  // fiche unifiée : liens vers chaque fiche liée + dissociation
    box.append('Fiches liées : ');
    data.members.forEach((m, i) => {
      if (i) box.append(el('span', '·', 'sep'));
      const a = el('a', `${m.source} (${m.chapters})`); a.href = seriesLink(m.url); a.title = 'Ouvrir la fiche de cette source seule'; box.append(a);
      if (data.members.length > 2) {  // à deux fiches, on dissocie le groupe entier
        const x = el('button', 'retirer', 'mini'); x.type = 'button'; x.title = `Retirer la fiche ${m.source} du groupe (rien n’est supprimé)`;
        x.setAttribute('aria-label', `Retirer la fiche ${m.source} du groupe`); x.onclick = () => removeMember(data, m); box.append(x);
      }
    });
    unlink.hidden = false; unlink.onclick = () => unlinkSeries({ group_id: data.id });
    try { if (!app.libRows.length || Date.now() - app.libLoadedAt > 60000) { app.libRows = await api('/api/series'); app.libLoadedAt = Date.now(); } } catch { /* sans bibliothèque : pas d’ajout proposé */ }
    if (app.current && app.current.group && app.current.id === data.id && addCandidates(data).length) {
      join.textContent = 'Ajouter une fiche…'; join.title = 'Relier une fiche d’une autre source à ce groupe (réversible)'; join.hidden = false; join.onclick = () => addToGroup(data);
    }
    return;
  }
  try {
    if (!app.libRows.length || Date.now() - app.libLoadedAt > 60000) { app.libRows = await api('/api/series'); app.libLoadedAt = Date.now(); }
  } catch { /* on propose quand même la recherche */ }
  if (!app.current || app.current.url !== data.url) return;  // une autre fiche s’est ouverte entre-temps
  if (data.group_id) {
    const names = app.libRows.filter(r => r.group_id === data.group_id).map(r => r.source);
    link.href = groupLink(data.group_id); link.textContent = 'Fiche unifiée →'; link.title = `Fiche réunissant ${names.length ? names.join(', ') : data.source}`; link.hidden = false;
    unlink.hidden = false; unlink.onclick = () => unlinkSeries(data);
    return;
  }
  const twin = twinOf(data);
  const cands = app.libRows.filter(r => r.source !== data.source && !r.group_id && r.url !== data.url);
  if (cands.length) {
    join.textContent = twin ? `Rassembler avec ${twin.source}` : 'Rassembler avec une fiche d’une autre source…';
    join.title = 'Relier cette fiche à celle de l’autre source (réversible)'; join.hidden = false;
    join.onclick = () => linkSeries(data, twin, true);
  }
  if (twin) { link.href = seriesLink(twin.url); link.textContent = `Voir ${twin.source} →`; link.title = 'Même titre dans votre bibliothèque'; link.hidden = false; }
  else { link.href = '#/decouvrir'; link.textContent = `Chercher sur ${otherSources(data)}`; link.title = `Lance une recherche de « ${data.title} »`; link.onclick = () => { app.pendingSearch = data.title; }; link.hidden = false; }
}
// Noms des autres sources (celles qui ne portent pas déjà cette fiche), pour le lien « Chercher sur … ».
export const otherSources = data => app.sources.filter(s => s.name !== data.source).map(s => s.name).join(' · ') || 'une autre source';
