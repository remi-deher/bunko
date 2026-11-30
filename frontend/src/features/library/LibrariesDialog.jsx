import { useState } from 'preact/hooks';
import { Button, Dialog, Field, Input, StatusText, Tag, ask } from '../../components/ui/index.js';
import { api, post } from '../../lib/api.js';
import { folderName } from '../../lib/logic.js';
import { plural } from '../../lib/util.js';
import { invalidateLibrary, libraries, loadLibraries } from '../../state/app.js';
import { FolderPicker } from './FolderPicker.jsx';
import './LibrariesDialog.css';

function LibraryRow({ lib: l, change }) {
  const [editing, setEditing] = useState(false), [name, setName] = useState(l.name);
  if (editing) {
    return (
      <li class="libs__row">
        <form class="libs__edit" onSubmit={async e => { e.preventDefault(); if (await change(() => api('/api/libraries/' + l.id, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name }) }))) setEditing(false); }}>
          <label class="sr-only" for={'libs-rename-' + l.id}>Nouveau nom de {l.name}</label>
          <Input id={'libs-rename-' + l.id} maxLength={100} required value={name} onInput={e => setName(e.currentTarget.value)} autoFocus />
          <Button type="submit" size="sm">Enregistrer</Button>
          <Button variant="secondary" size="sm" onClick={() => { setEditing(false); setName(l.name); }}>Annuler</Button>
        </form>
      </li>
    );
  }
  const locked = l.is_default || l.series_count > 0;
  const remove = async () => {
    const r = await ask({ title: `Supprimer « ${l.name} » ?`, text: 'La bibliothèque est retirée de la liste. Le dossier et ses fichiers ne sont pas touchés.', ok: 'Supprimer' });
    if (r.ok) change(() => api('/api/libraries/' + l.id, { method: 'DELETE' }));
  };
  return (
    <li class="libs__row">
      <div class="libs__info">
        <span class="libs__name"><b>{l.name}</b>{l.is_default && <Tag>par défaut</Tag>}</span>
        <small>{l.path}</small>
        <small>{plural(l.series_count, 'série', 'séries')}</small>
      </div>
      <div class="libs__actions">
        <Button variant="secondary" size="sm" aria-label={`Renommer la bibliothèque ${l.name}`} onClick={() => setEditing(true)}>Renommer</Button>
        <Button variant="secondary" size="sm" aria-label={`Supprimer la bibliothèque ${l.name}`} disabled={locked} onClick={remove}
          title={l.is_default ? 'La bibliothèque par défaut ne peut pas être supprimée.' : l.series_count ? 'Cette bibliothèque contient des séries.' : undefined}>Supprimer</Button>
      </div>
    </li>
  );
}

/** Gestion des bibliothèques : chaque bibliothèque range ses séries dans son propre dossier. */
export function LibrariesDialog({ open, onClose }) {
  const [status, setStatus] = useState(''), [name, setName] = useState(''), [path, setPath] = useState(''), [picking, setPicking] = useState(false);
  async function change(action) {
    setStatus('');
    try { await action(); } catch (err) { setStatus(err.message); return false; }
    invalidateLibrary(); await loadLibraries(); return true;
  }
  return (
    <>
      <Dialog open={open && !picking} onClose={() => { if (!picking) { setStatus(''); onClose(); } }} size="lg" title="Bibliothèques"
        footer={<Button variant="secondary" onClick={onClose}>Fermer</Button>}>
        <p>Chaque bibliothèque range ses séries dans son propre dossier. Une série garde sa bibliothèque : ses fichiers ne sont jamais déplacés.</p>
        <ul class="libs__list">{libraries.value.map(l => <LibraryRow key={l.id} lib={l} change={change} />)}</ul>
        <form class="libs__add" onSubmit={async e => { e.preventDefault(); if (await change(() => post('/api/libraries', { name, path: path.trim() }))) { setName(''); setPath(''); } }}>
          <h3>Ajouter une bibliothèque</h3>
          <Field label="Nom" for="libs-name">
            <Input id="libs-name" maxLength={100} required placeholder="Mangas, BD, Livres…" value={name} onInput={e => setName(e.currentTarget.value)} />
          </Field>
          <Field label="Dossier" for="libs-path">
            <div class="libs__path">
              <Input id="libs-path" required spellcheck={false} placeholder="/library/mangas" value={path} onInput={e => setPath(e.currentTarget.value)} />
              <Button variant="secondary" icon="folder" onClick={() => setPicking(true)}>Parcourir…</Button>
            </div>
          </Field>
          <div class="libs__submit"><Button type="submit">Ajouter la bibliothèque</Button></div>
        </form>
        <StatusText>{status}</StatusText>
      </Dialog>
      <FolderPicker open={open && picking} start={path.trim() || '/'} onClose={() => setPicking(false)}
        onPick={p => { setPicking(false); setPath(p); if (!name.trim()) setName(folderName(p)); }} />
    </>
  );
}
