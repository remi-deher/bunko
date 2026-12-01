import { useEffect, useState } from 'preact/hooks';
import { Button, Checkbox, ask } from '../../components/ui/index.js';
import { del, put } from '../../lib/api.js';
import { followLabel } from '../../lib/logic.js';
import { S, revision } from '../../lib/store.js';
import { ensureLibrary, invalidateLibrary, libRows, libraries, libraryName, loadLibraries, pending, sources, twinOf } from '../../state/app.js';
import { groupLink, navigate, seriesLink } from '../../state/router.js';
import { addCandidates, addToGroup, linkCandidates, linkSeries, removeMember, unlinkSeries } from './groups.js';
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
    button: <Button variant="outline-dark" icon="bell" aria-pressed={String(followed)} disabled={busy} onClick={toggle}
      title={followed ? 'Ne plus suivre cette série' : 'Vérifier automatiquement les nouveaux chapitres'}>{followed ? 'Suivie' : 'Suivre'}</Button>,
    status: error || followLabel(rows, Date.now() / 1000),
    auto: followed && <Checkbox class="hero__check" label="Télécharger automatiquement les nouveaux chapitres" disabled={busy}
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
    button: known && !(d.book_count > 0) && <Button variant="outline-dark" onClick={change}>Changer de bibliothèque</Button>,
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
      const params = new URLSearchParams({ url: d.url, ...(r.checked ? { delete_files: 'true' } : {}) });
      await del('/api/series?' + params);
      delete S.progress[d.url]; delete S.read[d.url]; delete S.seen[d.url]; delete S.prefs[d.url];
      revision.value++;
      current.value = null;
      invalidateLibrary(); loadLibraries();
      navigate('#/bibliotheque');
    } catch (err) {
      setStatus(err.message);
    } finally {
      setBusy(false);
    }
  }
  return {
    button: d && !d.group && <Button variant="outline-dark" disabled={busy} onClick={remove}>Retirer…</Button>,
  };
}

// Noms des autres sources (celles qui ne portent pas déjà cette fiche), pour le lien « Chercher sur … ».
const otherSources = data => sources.value.filter(s => s.name !== data.source).map(s => s.name).join(' · ') || 'une autre source';

/** Liens entre fiches : fiche unifiée, autre source, rassembler, dissocier. */
export function GroupActions() {
  const data = current.value;
  useEffect(() => { ensureLibrary(); }, [data && (data.group ? 'g' + data.id : data.url)]);
  libRows.value;  // se redessine quand la bibliothèque est chargée
  if (!data) return null;
  if (data.group) {
    return <>
      {addCandidates(data).length > 0 && <Button variant="outline-dark" title="Relier une fiche d’une autre source à ce groupe (réversible)" onClick={() => addToGroup(data)}>Ajouter une fiche…</Button>}
      <Button variant="outline-dark" onClick={() => unlinkSeries(data.id, data)}>Dissocier</Button>
    </>;
  }
  if (data.group_id) {
    const names = libRows.value.filter(r => r.group_id === data.group_id).map(r => r.source);
    return <>
      <Button variant="outline-dark" href={groupLink(data.group_id)} title={`Fiche réunissant ${names.length ? names.join(', ') : data.source}`}>Fiche unifiée →</Button>
      <Button variant="outline-dark" onClick={() => unlinkSeries(data.group_id, data)}>Dissocier</Button>
    </>;
  }
  const twin = twinOf(data), cands = linkCandidates(data);
  return <>
    {twin
      ? <Button variant="outline-dark" href={seriesLink(twin.url)} title="Même titre dans votre bibliothèque">Voir {twin.source} →</Button>
      : <Button variant="outline-dark" href="#/decouvrir" title={`Lance une recherche de « ${data.title} »`} onClick={() => { pending.search = data.title; }}>Chercher sur {otherSources(data)}</Button>}
    {cands.length > 0 && <Button variant="outline-dark" title="Relier cette fiche à celle de l’autre source (réversible)" onClick={() => linkSeries(data, twin, true)}>
      {twin ? `Rassembler avec ${twin.source}` : 'Rassembler avec une fiche d’une autre source…'}</Button>}
  </>;
}

/** Fiche unifiée : liens vers chaque fiche liée (et retrait d’une fiche quand il y en a plus de deux). */
export function GroupMembers() {
  const data = current.value;
  if (!data?.group) return null;
  return (
    <span class="hero__members">Fiches liées :{' '}
      {data.members.map((m, i) => (
        <span key={m.url} class="hero__member">
          {i > 0 && <span aria-hidden="true">·</span>}
          <a href={seriesLink(m.url)} title="Ouvrir la fiche de cette source seule">{m.source} ({m.chapters})</a>
          {data.members.length > 2 && <button type="button" class="hero__remove" title={`Retirer la fiche ${m.source} du groupe (rien n’est supprimé)`}
            aria-label={`Retirer la fiche ${m.source} du groupe`} onClick={() => removeMember(data, m)}>retirer</button>}
        </span>
      ))}
    </span>
  );
}
