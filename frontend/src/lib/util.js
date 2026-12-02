// Fonctions pures de mise en forme (sans DOM) : testées par tests/js/logic.test.mjs.
export const plural = (n, one, many) => `${n} ${n > 1 ? many : one}`;
// Le mot seul, accordé au nombre (« lus », « téléchargé ») : quand le nombre est écrit ailleurs.
export const word = (n, one, many) => (n > 1 ? many : one);

// Classes CSS : les valeurs vides (false, undefined, '') sont ignorées.
export const cx = (...parts) => parts.filter(Boolean).join(' ');

// Nombre décimal à la française (« 1,5 »), avec `digits` chiffres après la virgule.
export const fmtDecimal = (x, digits = 1) => x.toLocaleString('fr-FR', { minimumFractionDigits: digits, maximumFractionDigits: digits });

export const norm = t => (t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
export function fmtDuration(sec) {
  if (sec < 60) return 'moins d’une minute';
  if (sec < 3600) return Math.round(sec / 60) + ' min';
  return Math.floor(sec / 3600) + ' h ' + String(Math.round((sec % 3600) / 60)).padStart(2, '0') + ' min';
}

export function fmtSize(n) {
  if (n >= 1e9) return fmtDecimal(n / 1e9) + ' Go';
  if (n >= 1e6) return fmtDecimal(n / 1e6) + ' Mo';
  return Math.max(1, Math.round(n / 1e3)) + ' Ko';
}
export const fmtDate = t => new Date(t * 1000).toLocaleDateString('fr-FR', { day: 'numeric', month: 'long', year: 'numeric' });
export const num = x => Number(x);

// Clé de comparaison des titres : seule une clé identique fait proposer « Même série ? ». Aucune similarité floue.
// Ignorés : casse, accents, ponctuation, article initial (« The », « Le », « La », « Les », « L’ ») et mentions de langue ou de format
// entre parenthèses ou crochets (« (VF) », « [Manga] »...). Toute autre mention reste distinctive : « Ma série » et
// « Ma série (Remake) » sont deux séries, tout comme un titre avec un sous-titre en plus.
const TAGS = /[([]\s*(?:manga|manhwa|manhua|webtoon|vf|vostfr|vo|fr|scan|scans)\s*[)\]]/g;
const ARTICLE = /^(?:l['’]|(?:the|le|la|les)\s+)/;
export const titleKey = t => norm(t).replace(TAGS, ' ').trim().replace(ARTICLE, '').replace(/[^a-z0-9]+/g, ' ').trim();
