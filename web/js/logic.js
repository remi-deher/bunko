// Logique pure de l'interface (sans DOM ni état global) : testée par tests/js/logic.test.mjs.
import { num, plural } from './util.js';

// Plages : "1-20", "1-5, 8, 12.5" (« – » accepté) → [[début, fin], …]
export function parseRange(text) {
  const parts = text.replace(/[–—]/g, '-').replace(/;/g, ',').split(',').map(x => x.trim()).filter(Boolean);
  if (!parts.length) throw Error('Saisissez une plage, par exemple 1-20.');
  return parts.map(p => {
    const m = p.replace(/\s+/g, '').match(/^(\d+(?:[.,]\d+)?)(?:-(\d+(?:[.,]\d+)?))?$/);
    if (!m) throw Error(`« ${p} » n’est pas valide. Exemples : 1-20 ou 5, 8, 12.5`);
    const a = num(m[1].replace(',', '.')), b = m[2] ? num(m[2].replace(',', '.')) : a;
    if (b < a) throw Error(`La plage ${p} est à l’envers.`);
    return [a, b];
  });
}

// Texte court d'une liste de chapitres, regroupés en plages selon l'ordre `chapters` de la fiche.
export function describe(chapters, list) {
  const order = new Map(chapters.map((n, i) => [n, i]));
  const sorted = [...list].sort((a, b) => order.get(a) - order.get(b));
  const runs = [];
  for (const n of sorted) {
    const last = runs[runs.length - 1];
    if (last && order.get(n) === order.get(last[1]) + 1) last[1] = n; else runs.push([n, n]);
  }
  const txt = runs.slice(0, 4).map(([a, b]) => a === b ? a : `${a} à ${b}`).join(', ') + (runs.length > 4 ? ` … (${runs.length} plages)` : '');
  return (list.length === 1 ? 'chapitre ' : 'chapitres ') + txt;
}

// Fiche unifiée : répartition des chapitres sélectionnés entre les sources (même règle que le serveur, qui fait foi).
// `group` : la fiche unifiée ; `stateOf(n)` : état d'un chapitre ; `redo` : refaire les chapitres déjà téléchargés.
export function buildPlan(group, list, stateOf, { redo, shortOf }) {
  const order = [group.preferred, ...group.members.map(m => m.url).filter(u => u !== group.preferred)];
  const srcOf = Object.fromEntries(group.members.map(m => [m.url, m.source]));
  const lists = Object.fromEntries(group.members.map(m => [m.url, new Set(m.chapter_list)]));
  const plan = {}, skipped = [];
  for (const ch of list) {
    const st = stateOf(ch);
    if (st.state === 'en-cours' || st.state === 'en-attente') { skipped.push([ch, 'déjà dans une tâche active']); continue; }
    let cands = order.filter(u => lists[u].has(ch));
    if (st.state === 'telecharge') {
      if (!redo) { skipped.push([ch, `déjà téléchargé (${shortOf(st.source)})`]); continue; }
      cands = cands.filter(u => (st.per_source || {})[srcOf[u]] !== 'telecharge');
      if (!cands.length) { skipped.push([ch, 'déjà téléchargé, aucune autre source']); continue; }
    }
    (plan[cands[0]] = plan[cands[0]] || []).push(ch);
  }
  return { plan, skipped, order, srcOf };
}

export function planText(gp) {
  const bits = [];
  for (const u of gp.order) if (gp.plan[u]) bits.push(`${plural(gp.plan[u].length, 'chapitre', 'chapitres')} depuis ${gp.srcOf[u]}${u !== gp.order[0] ? ' (repli)' : ''}`);
  if (gp.skipped.length) bits.push(`${plural(gp.skipped.length, 'chapitre ignoré', 'chapitres ignorés')} (${[...new Set(gp.skipped.map(x => x[1]))].join(' ; ')})`);
  return bits.join(' · ') || 'Rien à télécharger.';
}
