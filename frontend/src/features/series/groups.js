import { ask } from '../../components/ui/index.js';
import { api, post } from '../../lib/api.js';
import { emit } from '../../lib/bus.js';
import { plural, titleKey } from '../../lib/util.js';
import { fetchLibrary, libRows } from '../../state/app.js';
import { groupLink, navigate, seriesLink } from '../../state/router.js';

/* ---------- Groupes : relier les fiches d’une même série (rien n’est fusionné ni supprimé) ---------- */
// Après un changement, la bibliothèque est rechargée et la fiche ouverte se met à jour (événement « groups:changed »).
async function afterGroupChange() {
  await fetchLibrary();
  emit('groups:changed');
}
const fail = (title, err) => ask({ title, text: err.message, ok: 'Fermer', info: true });
// Option de la liste : titre, source, nombre de chapitres, et un avertissement quand le titre diffère de celui de la fiche de départ
// (« Overgeared » et « Overgeared (Remake) » sont deux séries).
const label = (c, from) => `${titleKey(c.title) !== titleKey(from.title) ? '⚠ titre différent : ' : ''}${c.title} (${c.source}) · ${plural(c.chapters.length, 'chapitre', 'chapitres')}`;

// Fiches non groupées d’une autre source que `row`.
export const linkCandidates = row => libRows.value.filter(r => r.source !== row.source && !r.group_id && r.url !== row.url);
// Fiches non groupées d’une source absente du groupe.
export const addCandidates = g => libRows.value.filter(r => !r.group_id && !g.members.some(m => m.source === r.source));

export async function linkSeries(row, preselect, open) {
  const cands = linkCandidates(row);
  if (!cands.length) return;
  const r = await ask({
    title: 'Rassembler les fiches',
    text: `« ${row.title} » (${row.source}, ${plural(row.chapters.length, 'chapitre', 'chapitres')}) sera relié à une fiche d’une autre source. Vérifiez que c’est bien la même série : une fiche au titre différent (⚠) peut être une autre version. Les fichiers, la progression et les tâches ne sont pas modifiés ; vous pourrez dissocier à tout moment.`,
    ok: 'Rassembler', label: 'Fiche à relier', selected: preselect && preselect.url, options: cands.map(c => ({ value: c.url, label: label(c, row) })),
  });
  if (!r.ok) return;
  try {
    const g = await post('/api/groups', { urls: [row.url, r.value] });
    if (open) { await fetchLibrary(); navigate(groupLink(g.id)); } else await afterGroupChange();
  } catch (err) { await fail('Impossible de rassembler', err); }
}

export async function addToGroup(g) {
  const cands = addCandidates(g);
  if (!cands.length) return;
  const r = await ask({
    title: 'Ajouter une fiche au groupe', text: `Une fiche d’une autre source sera reliée à « ${g.title} ». Les fichiers, la progression et les tâches ne sont pas modifiés.`,
    ok: 'Ajouter', label: 'Fiche à ajouter', selected: (cands.find(c => titleKey(c.title) === titleKey(g.title)) || {}).url,
    options: cands.map(c => ({ value: c.url, label: label(c, g) })),
  });
  if (!r.ok) return;
  try { await post(`/api/groups/${g.id}/members`, { url: r.value }); await afterGroupChange(); }
  catch (err) { await fail('Impossible d’ajouter', err); }
}

export async function removeMember(g, m) {
  const r = await ask({ title: 'Retirer cette fiche ?', text: `La fiche ${m.source} quitte le groupe et redevient indépendante. Aucun fichier, aucune progression et aucune tâche n’est supprimé.`, ok: 'Retirer' });
  if (!r.ok) return;
  try { await api(`/api/groups/${g.id}/members?` + new URLSearchParams({ url: m.url }), { method: 'DELETE' }); await afterGroupChange(); }
  catch (err) { await fail('Impossible de retirer', err); }
}

// `current` : fiche affichée (pour revenir à la fiche de la source préférée quand on dissocie le groupe ouvert).
export async function unlinkSeries(groupId, current) {
  const r = await ask({ title: 'Dissocier les fiches ?', text: 'Les fiches redeviennent indépendantes. Aucun fichier, aucune progression et aucune tâche n’est supprimé.', ok: 'Dissocier' });
  if (!r.ok) return;
  try {
    await api('/api/groups/' + groupId, { method: 'DELETE' });
    if (current && current.group && current.id === groupId) { await fetchLibrary(); navigate(seriesLink(current.url)); }
    else await afterGroupChange();
  } catch (err) { await fail('Impossible de dissocier', err); }
}
