import { useEffect, useState } from 'preact/hooks';
import { Checkbox, Button, ask } from '../../components/ui/index.js';
import { del, put, withQuery } from '../../lib/api.js';
import { followLabel } from '../../lib/logic.js';
import { forgetSeries } from '../../lib/store.js';
import { ensureLibrary, invalidateLibrary, libRows, libraries, libraryName, loadLibraries, pending, sources, twinOf } from '../../state/app.js';
import { groupLink, navigate, seriesLink } from '../../state/router.js';
import { addCandidates, addToGroup, linkCandidates, linkSeries, unlinkSeries } from './groups.js';
import { current } from './store.js';

const rowsOf = cur => cur.group ? cur.members : [cur];

/** Suivi automatique de la série : bouton « Suivre » et case « Télécharger automatiquement ». */
export function useFollow() {
  const cur = current.value, [busy, setBusy] = useState(false), [error, setError] = useState(''), [, redraw] = useState(0);
  const rows = cur ? rowsOf(cur) : [], followed = rows.length > 0 && rows.every(r => r.follow);
  async function update(body, errPrefix) {
    setBusy(true); setError('');
    try { for (const r of rows) { const d = await put('/api/series/follow', { url: r.url, ...body(r) }); r.follow = d.follow; r.auto_download = d.auto_download; } }
    catch (err) { setError(errPrefix + err.message); }
    setBusy(false); invalidateLibrary(); redraw(n => n + 1);
  }
  const toggle = () => update(() => ({ follow: !followed }), 'Impossible de modifier le suivi : ');
  async function setAuto(want) {
    if (want) {
      const r = await ask({
        title: 'Télécharger automatiquement ?', ok: 'Activer',
        text: 'Les nouveaux chapitres seront téléchargés sans confirmation, avec vos derniers réglages (format, lecture, regroupement), dans la limite fixée dans le panneau « Suivi automatique » (20 par défaut) par actualisation. Vous les retrouverez dans Téléchargements.',
      });
      if (!r.ok) { redraw(n => n + 1); return; }
    }
    update(() => ({ follow: true, auto_download: want }), 'Impossible de modifier le téléchargement automatique : ');
  }
  return {
    followed,
    button: <Button variant="secondary" icon="bell" aria-pressed={String(followed)} disabled={busy} onClick={toggle}
      title={followed ? 'Ne plus suivre cette série' : 'Vérifier automatiquement les nouveaux chapitres'}>{followed ? 'Suivie' : 'Suivre'}</Button>,
    status: error || followLabel(rows, Date.now() / 1000),
    auto: followed && <Checkbox label="Télécharger automatiquement les nouveaux chapitres" disabled={busy}
      checked={rows.every(r => r.auto_download)} onChange={e => setAuto(e.currentTarget.checked)} />,
  };
}

/** Bibliothèque de la série : étiquette et changement (tant qu’aucun livre n’a été créé : les fichiers ne sont jamais déplacés). */
export function useSeriesLibrary(setStatus) {
  const d = current.value, known = d && !d.group && d.library_id != null && libraries.value.length > 1;
  async function change() {
    const r = await ask({
      title: 'Changer de bibliothèque', text: 'Les livres et les images de cette série seront créés dans le dossier de la bibliothèque choisie.', ok: 'Changer',
      label: 'Bibliothèque', options: libraries.value.map(l => ({ label: l.name, value: String(l.id) })), selected: String(d.library_id),
    });
    if (!r.ok || Number(r.value) === d.library_id) return;
    try { await put('/api/series/library', { url: d.url, library_id: Number(r.value) }); } catch (err) { setStatus(err.message); return; }
    current.value = { ...d, library_id: Number(r.value) }; invalidateLibrary(); loadLibraries();
  }
  return {
    tag: known ? libraryName(d.library_id) : null,
    item: known && !(d.book_count > 0) ? { label: 'Changer de bibliothèque', onSelect: change } : null,
  };
}

/** Retrait d’une fiche de la bibliothèque (et suppression facultative des fichiers sur le disque). */
export function useDeleteSeries(setStatus) {
  const d = current.value, [busy, setBusy] = useState(false);
  async function remove() {
    if (!d || d.group) return;
    const r = await ask({
      title: `Retirer « ${d.title} » ?`,
      text: 'Cette série et votre progression de lecture seront retirées de Bunko.',
      checkLabel: 'Supprimer aussi les livres et images téléchargés sur le disque',
      ok: 'Retirer la série',
      danger: true,
    });
    if (!r.ok) return;
    setBusy(true); setStatus('');
    try {
      await del(withQuery('/api/series', { url: d.url, delete_files: r.checked || undefined }));
      forgetSeries(d.url);
      current.value = null;
      invalidateLibrary(); loadLibraries();
      navigate('#/bibliotheque');
    } catch (err) {
      setStatus(err.message);
    } finally {
      setBusy(false);
    }
  }
  return { item: d && !d.group && !busy ? { label: 'Retirer de la bibliothèque…', onSelect: remove, danger: true } : null };
}

// Noms des autres sources (celles qui ne portent pas déjà cette fiche), pour le lien « Chercher sur … ».
const otherSources = data => sources.value.filter(s => s.name !== data.source).map(s => s.name).join(' · ') || 'une autre source';

/** Liens entre fiches (entrées du menu « Plus ») : fiche unifiée, autre source, rassembler, dissocier. */
export function useGroupItems() {
  const data = current.value;
  useEffect(() => { ensureLibrary(); }, [data && (data.group ? 'g' + data.id : data.url)]);
  libRows.value;  // se redessine quand la bibliothèque est chargée
  if (!data) return [];
  if (data.group) {
    return [
      addCandidates(data).length > 0 && { label: 'Ajouter une fiche…', onSelect: () => addToGroup(data) },
      { label: 'Dissocier le groupe', onSelect: () => unlinkSeries(data.id, data) },
    ].filter(Boolean);
  }
  if (data.group_id) {
    return [
      { label: 'Ouvrir la fiche unifiée', onSelect: () => navigate(groupLink(data.group_id)) },
      { label: 'Dissocier', onSelect: () => unlinkSeries(data.group_id, data) },
    ];
  }
  const twin = twinOf(data), cands = linkCandidates(data);
  return [
    twin
      ? { label: `Voir la fiche ${twin.source}`, onSelect: () => navigate(seriesLink(twin.url)) }
      : { label: `Chercher sur ${otherSources(data)}`, onSelect: () => { pending.search = data.title; navigate('#/decouvrir'); } },
    cands.length > 0 && { label: twin ? `Rassembler avec ${twin.source}` : 'Rassembler avec une fiche d’une autre source…', onSelect: () => linkSeries(data, twin, true) },
  ].filter(Boolean);
}

