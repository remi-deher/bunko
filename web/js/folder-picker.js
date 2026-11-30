import { api, post } from './api.js';
import { pathCrumbs } from './logic.js';
import { $, el } from './util.js';

/* ---------- Explorateur de dossiers du serveur : on part de la racine (en Docker, celle du conteneur) ---------- */
// Renvoie le chemin choisi, ou null si la fenêtre est fermée sans choix.
export function pickFolder({ start = '/' } = {}) {
  const dlg = $('#picker'), list = $('#picker-list'), status = $('#picker-status'), ok = $('#picker-ok'), form = $('#picker-new');
  let here = null, chosen = null;
  const fail = err => { status.textContent = err.message; };

  function show(d) {
    here = d;
    status.textContent = d.path && !d.writable ? 'Ce dossier n’est pas inscriptible : choisissez-en un autre.' : '';
    ok.disabled = !d.path || !d.writable; $('#picker-mkdir').disabled = !d.path || !d.writable;
    form.hidden = true;
    const crumbs = $('#picker-crumbs'); crumbs.replaceChildren();
    for (const c of d.path ? pathCrumbs(d.path) : []) {
      const b = el('button', c.name, 'crumb'); b.type = 'button'; b.onclick = () => load(c.path);
      if (c.path === d.path) b.setAttribute('aria-current', 'location');
      crumbs.append(b);
    }
    list.replaceChildren();
    const item = (label, path, cls) => { const li = el('li'), b = el('button', label, 'picker-item' + (cls ? ' ' + cls : '')); b.type = 'button'; b.onclick = () => load(path); li.append(b); list.append(li); };
    if (d.parent) item('.. (dossier parent)', d.parent, 'up');
    for (const e of d.entries) item(e.name, e.path);
    if (!d.entries.length) list.append(el('li', 'Aucun sous-dossier.', 'picker-none'));
  }

  async function load(path) {
    status.textContent = 'Chargement…';
    try {
      const d = await api('/api/libraries/browse' + (path ? '?' + new URLSearchParams({ path }) : ''));
      if (!d.path && d.entries.length === 1) return load(d.entries[0].path);  // une seule racine : on l'ouvre
      show(d);
    } catch (err) {
      if (path && here === null) return load(null);  // chemin de départ inutilisable : on repart de la racine
      fail(err);
    }
  }

  return new Promise(resolve => {
    dlg.addEventListener('close', () => resolve(chosen), { once: true });
    ok.onclick = () => { chosen = here && here.path; dlg.close(); };
    $('#picker-cancel').onclick = () => dlg.close();
    $('#picker-mkdir').onclick = () => { form.hidden = false; $('#picker-new-name').value = ''; $('#picker-new-name').focus(); };
    $('#picker-new-cancel').onclick = () => { form.hidden = true; $('#picker-mkdir').focus(); };
    form.onsubmit = async e => {
      e.preventDefault();
      try { show(await post('/api/libraries/browse/mkdir', { parent: here.path, name: $('#picker-new-name').value })); } catch (err) { fail(err); }
    };
    here = null; status.textContent = ''; list.replaceChildren(); dlg.showModal(); load(start);
  });
}
