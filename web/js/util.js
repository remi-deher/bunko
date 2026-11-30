export const $ = s => document.querySelector(s);
export const $$ = s => [...document.querySelectorAll(s)];
export const el = (tag, text, cls) => { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; };
export const plural = (n, one, many) => `${n} ${n > 1 ? many : one}`;
export const setText = (sel, text) => { $(sel).textContent = text; };

export const norm = t => (t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
export function fmtDuration(sec) {
  if (sec < 60) return 'moins d’une minute';
  if (sec < 3600) return Math.round(sec / 60) + ' min';
  return Math.floor(sec / 3600) + ' h ' + String(Math.round((sec % 3600) / 60)).padStart(2, '0') + ' min';
}

export function fmtSize(n) {
  if (n >= 1e9) return (n / 1e9).toFixed(1).replace('.', ',') + ' Go';
  if (n >= 1e6) return (n / 1e6).toFixed(1).replace('.', ',') + ' Mo';
  return Math.max(1, Math.round(n / 1e3)) + ' Ko';
}
export const fmtDate = t => new Date(t * 1000).toLocaleDateString('fr-FR', { day: 'numeric', month: 'long', year: 'numeric' });
export const num = x => Number(x);

// Deux fiches sont « la même série » si leurs titres sont identiques à la casse, aux accents et à la ponctuation près.
// « Overgeared » et « Overgeared (Remake) » restent donc deux séries distinctes.
export const titleKey = t => norm(t).replace(/[^a-z0-9]+/g, ' ').trim();
