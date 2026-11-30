import { api, post, put } from './api.js';
import { ask } from './components.js';
import { pickFolder } from './folder-picker.js';
import { activeLibraryId, folderName } from './logic.js';
import { app, emit, on } from './state.js';
import { S, setSetting } from './store.js';
import { $, el, plural, setText } from './util.js';

/* ---------- Bibliothèques : sélecteur, gestion, bibliothèque d'une série ---------- */
export const libraryName = id => (app.libraries.find(l => l.id === id) || {}).name || '';
// Bibliothèque où ranger une nouvelle série : la bibliothèque active, sinon la bibliothèque par défaut (choix du serveur).
export const newSeriesLibrary = () => app.library === 'all' ? undefined : app.library;

export async function loadLibraries() {
  try { app.libraries = await api('/api/libraries'); } catch { app.libraries = []; }
  app.library = activeLibraryId(S.settings.library, app.libraries);
  renderSwitch(); renderSeriesLibrary();
  emit('libraries:changed');
}

function renderSwitch() {
  const sel = $('#lib-select'); sel.replaceChildren(new Option('Toutes les bibliothèques', 'all'));
  for (const l of app.libraries) sel.append(new Option(`${l.name} (${l.series_count})`, String(l.id)));
  sel.value = String(app.library);
  $('#lib-switch').hidden = app.libraries.length < 2;
}
$('#lib-select').addEventListener('change', e => {
  app.library = e.target.value === 'all' ? 'all' : Number(e.target.value);
  setSetting('library', e.target.value); emit('libraries:changed');
});

/* ----- Fenêtre de gestion ----- */
const status = text => { setText('#libs-status', text || ''); };
async function change(action) {
  status('');
  try { await action(); } catch (err) { status(err.message); return false; }
  app.libLoadedAt = 0; await loadLibraries(); renderManage(); return true;
}

function row(l) {
  const li = el('li', undefined, 'libs-row'), info = el('div', undefined, 'libs-info');
  info.append(el('b', l.name), l.is_default ? el('em', 'par défaut', 'source-tag') : '', el('small', l.path, 'muted'), el('small', plural(l.series_count, 'série', 'séries'), 'muted'));
  const actions = el('div', undefined, 'libs-actions');
  const rename = el('button', 'Renommer', 'secondary'); rename.type = 'button';
  rename.setAttribute('aria-label', `Renommer la bibliothèque ${l.name}`);
  rename.onclick = () => editName(li, l);
  const del = el('button', 'Supprimer', 'secondary'); del.type = 'button';
  del.setAttribute('aria-label', `Supprimer la bibliothèque ${l.name}`);
  del.disabled = l.is_default || l.series_count > 0;
  if (l.is_default) del.title = 'La bibliothèque par défaut ne peut pas être supprimée.';
  else if (l.series_count) del.title = 'Cette bibliothèque contient des séries.';
  del.onclick = async () => {
    const r = await ask({ title: `Supprimer « ${l.name} » ?`, text: 'La bibliothèque est retirée de la liste. Le dossier et ses fichiers ne sont pas touchés.', ok: 'Supprimer' });
    if (r.ok) change(() => api('/api/libraries/' + l.id, { method: 'DELETE' }));
  };
  actions.append(rename, del); li.append(info, actions);
  return li;
}

function editName(li, l) {
  const form = el('form', undefined, 'libs-edit'), input = el('input'), label = el('label', `Nouveau nom de ${l.name}`, 'sr');
  input.type = 'text'; input.value = l.name; input.maxLength = 100; input.required = true; input.id = 'libs-rename-' + l.id; label.htmlFor = input.id;
  const save = el('button', 'Enregistrer'), cancel = el('button', 'Annuler', 'secondary'); cancel.type = 'button';
  form.append(label, input, save, cancel); li.replaceChildren(form); input.focus(); input.select();
  cancel.onclick = renderManage;
  form.onsubmit = e => { e.preventDefault(); change(() => api('/api/libraries/' + l.id, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: input.value }) })); };
}

function renderManage() { $('#libs-list').replaceChildren(...app.libraries.map(row)); }

$('#lib-manage').addEventListener('click', () => { status(''); renderManage(); $('#libs').showModal(); });
$('#libs-close').addEventListener('click', () => $('#libs').close());
$('#libs-browse').addEventListener('click', async () => {
  const path = await pickFolder({ start: $('#libs-path').value.trim() || '/' });
  if (!path) { $('#libs-browse').focus(); return; }
  $('#libs-path').value = path;
  if (!$('#libs-name').value.trim()) $('#libs-name').value = folderName(path);
  $('#libs-name').focus();
});
$('#libs-add').addEventListener('submit', async e => {
  e.preventDefault();
  const body = { name: $('#libs-name').value, path: $('#libs-path').value.trim() };
  if (await change(() => post('/api/libraries', body))) { $('#libs-name').value = ''; $('#libs-path').value = ''; }
});

/* ----- Bibliothèque de la série affichée ----- */
export function renderSeriesLibrary() {
  const d = app.current, tag = $('#serie-library'), btn = $('#library-change');
  const known = d && !d.group && d.library_id != null && app.libraries.length > 1;
  tag.hidden = !known; tag.textContent = known ? libraryName(d.library_id) : '';
  // Les fichiers ne sont jamais déplacés : la bibliothèque ne change que tant que la série n'a aucun livre.
  btn.hidden = !known || d.book_count > 0;
}
$('#library-change').addEventListener('click', async () => {
  const d = app.current; if (!d) return;
  const r = await ask({
    title: 'Changer de bibliothèque', text: 'Les livres et les images de cette série seront créés dans le dossier de la bibliothèque choisie.', ok: 'Changer',
    label: 'Bibliothèque', options: app.libraries.map(l => ({ label: l.name, value: String(l.id) })), selected: String(d.library_id),
  });
  if (!r.ok || Number(r.value) === d.library_id) return;
  try { await put('/api/series/library', { url: d.url, library_id: Number(r.value) }); } catch (err) { setText('#refresh-status', err.message); return; }
  d.library_id = Number(r.value); app.libLoadedAt = 0; renderSeriesLibrary(); loadLibraries();
});

on('sse:library', () => loadLibraries());
