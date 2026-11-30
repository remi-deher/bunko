import { $, el, setText } from './util.js';

export function empty(parent, title, desc, action) {
  parent.replaceChildren();
  const d = el('div', undefined, 'empty');
  d.append(el('b', title), el('span', desc));
  if (action) {
    if (action.href) { const a = el('a', action.text, 'linkbtn'); a.href = action.href; d.append(a); }
    else { const b = el('button', action.text, 'secondary'); b.type = 'button'; b.onclick = action.onclick; d.append(b); }
  }
  parent.append(d);
}

export function coverEl(series, big) {
  const box = el('div', undefined, 'cover' + (big ? ' big' : ''));
  const placeholder = () => { box.replaceChildren(); const p = el('span', (series.title || '?').trim().charAt(0).toUpperCase(), 'cover-ph'); p.setAttribute('aria-hidden', 'true'); box.append(p); };
  if (series.cover) {
    const img = new Image();
    img.alt = `Couverture de ${series.title}`; img.loading = 'lazy'; img.referrerPolicy = 'no-referrer';
    img.addEventListener('error', placeholder); img.src = series.cover; box.append(img);
  } else placeholder();
  return box;
}

// Boîte de dialogue générique : confirmation, avec ou sans liste de choix.
export function ask({ title, text, ok = 'Confirmer', info = false, label, options, selected }) {
  const dlg = $('#ask');
  setText('#ask-title', title); setText('#ask-text', text); setText('#ask-ok', ok);
  $('#ask-cancel').hidden = info;
  $('#ask-field').hidden = !options;
  if (options) {
    setText('#ask-label', label); const sel = $('#ask-select'); sel.replaceChildren();
    for (const o of options) sel.append(new Option(o.label, o.value));
    if (selected) sel.value = selected;
  }
  return new Promise(resolve => {
    $('#ask-form').onsubmit = e => { e.preventDefault(); dlg.close(); resolve({ ok: true, value: options ? $('#ask-select').value : null }); };
    $('#ask-cancel').onclick = () => { dlg.close(); resolve({ ok: false }); };
    dlg.oncancel = () => resolve({ ok: false });  // touche Échap
    dlg.showModal();
  });
}
