import { useEffect, useRef, useState } from 'preact/hooks';
import { Button, Dialog, Input, StatusText } from '../../components/ui/index.js';
import { api, post } from '../../lib/api.js';
import { pathCrumbs } from '../../lib/logic.js';
import './FolderPicker.css';

/**
 * Explorateur des dossiers du serveur (en Docker, ceux du conteneur).
 * open, start : dossier de départ ; onPick(chemin) ; onClose().
 */
export function FolderPicker({ open, start = '/', onPick, onClose }) {
  const [here, setHere] = useState(null), [status, setStatus] = useState(''), [creating, setCreating] = useState(false), [name, setName] = useState('');
  const ctrlRef = useRef(null);

  async function load(path, first) {
    ctrlRef.current?.abort();
    const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    ctrlRef.current = ctrl;
    setStatus('Chargement…');
    try {
      const d = await api('/api/libraries/browse' + (path ? '?' + new URLSearchParams({ path }) : ''), ctrl ? { signal: ctrl.signal } : undefined);
      if (ctrlRef.current !== ctrl) return;
      if (!d.path && d.entries.length === 1) return load(d.entries[0].path);  // une seule racine : on l'ouvre
      show(d);
    } catch (err) {
      if (err?.name === 'AbortError' || ctrlRef.current !== ctrl) return;
      if (path && first) return load(null);  // chemin de départ inutilisable : on repart de la racine
      setStatus(err.message);
    }
  }
  function show(d) {
    setHere(d); setCreating(false);
    setStatus(d.path && !d.writable ? 'Ce dossier n’est pas inscriptible : choisissez-en un autre.' : '');
  }
  useEffect(() => {
    if (open) { setHere(null); load(start, true); }
    return () => { ctrlRef.current?.abort(); ctrlRef.current = null; };
  }, [open]);

  async function mkdir(e) {
    e.preventDefault();
    try { show(await post('/api/libraries/browse/mkdir', { parent: here.path, name })); } catch (err) { setStatus(err.message); }
  }
  const usable = here && here.path && here.writable;
  return (
    <Dialog open={open} onClose={onClose} size="lg" title="Choisir un dossier"
      footer={<>
        <Button variant="secondary" icon="folder" disabled={!usable} onClick={() => { setCreating(true); setName(''); }}>Nouveau dossier</Button>
        <span class="picker__spacer" />
        <Button variant="secondary" onClick={onClose}>Annuler</Button>
        <Button disabled={!usable} onClick={() => onPick(here.path)}>Choisir ce dossier</Button>
      </>}>
      {here?.path && (
        <nav class="picker__crumbs" aria-label="Chemin du dossier">
          {pathCrumbs(here.path).map(c => (
            <button key={c.path} type="button" class="picker__crumb" aria-current={c.path === here.path ? 'location' : undefined} onClick={() => load(c.path)}>{c.name}</button>
          ))}
        </nav>
      )}
      <StatusText>{status}</StatusText>
      {here && (
        <ul class="picker__list">
          {here.parent && <li><button type="button" class="picker__item picker__item--up" onClick={() => load(here.parent)}>.. (dossier parent)</button></li>}
          {here.entries.map(e => <li key={e.path}><button type="button" class="picker__item" onClick={() => load(e.path)}>{e.name}</button></li>)}
          {!here.entries.length && <li class="picker__none">Aucun sous-dossier.</li>}
        </ul>
      )}
      {creating && (
        <form class="picker__new" onSubmit={mkdir}>
          <label class="sr-only" for="picker-new-name">Nom du nouveau dossier</label>
          <Input id="picker-new-name" maxLength={255} required placeholder="Nom du nouveau dossier" value={name} onInput={e => setName(e.currentTarget.value)} autoFocus />
          <Button type="submit">Créer</Button>
          <Button variant="secondary" onClick={() => setCreating(false)}>Annuler</Button>
        </form>
      )}
    </Dialog>
  );
}
