// Mise en forme des tâches de téléchargement (fonctions pures).
import { chapterNumber, describe, lowerName, unitNoun } from '../../lib/logic.js';
import { fmtDuration, plural } from '../../lib/util.js';

export const STATUS = {
  'en attente': ['En attente', 'wait'], 'en cours': ['En cours', 'run'], 'terminé': ['Terminée', 'done'],
  interrompu: ['Interrompue', 'err'], 'annulé': ['Annulée', 'warn'], erreur: ['Erreur', 'err'],
};
export const isActive = r => r.status === 'en attente' || r.status === 'en cours';

export function jobSummary(row) {
  const ch = row.selection.split(',');
  const grouping = row.grouping === 'chapitre' ? 'un fichier par chapitre' : row.grouping === 'ensemble' ? 'un seul livre' : `livres de ${row.size} chapitres`;
  const fmt = { cbz: 'CBZ', pdf: 'PDF', 'les-deux': 'CBZ et PDF' }[row.format] || row.format;
  const noun = unitNoun(ch), mixed = noun[0] === 'élément';
  const edge = n => (mixed ? lowerName(n) : chapterNumber(n)); // un mélange nomme chaque bout : « chapitre 374 à volume 3 »
  const range = ch.length > 3 ? `${plural(ch.length, noun[0], noun[1])} (${edge(ch[0])} à ${edge(ch[ch.length - 1])})`
    : mixed ? describe(ch, ch) : `${ch.length > 1 ? noun[1] : noun[0]} ${ch.map(chapterNumber).join(', ')}`;
  return `${range} · ${row.lecture} · ${fmt} · ${grouping}`;
}

export function lastError(row) {
  const lines = (row.detail || '').split('\n').filter(Boolean);
  const l = [...lines].reverse().find(x => /erreur|impossible|bloqu|403/i.test(x));
  return l ? l.trim() : '';
}

// Avancement estimé (0 à 0,99) d’une tâche en cours, ou null s’il est encore inconnu.
export const fractionOf = row => { const p = row.progress || {}; return p.started ? Math.min(.99, (p.started - 1 + (p.image && p.images ? p.image / p.images : 0)) / row.chapter_count) : null; };

export const hourOf = row => new Date(row.created * 1000).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });

export function dayLabel(created, now = new Date()) {
  const d = new Date(created * 1000), start = x => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((start(now) - start(d)) / 86400000);
  if (diff <= 0) return 'Aujourd’hui';
  if (diff === 1) return 'Hier';
  return d.toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' });
}

// Temps restant d’après deux mesures espacées d’au moins 8 s.
const etaSamples = new Map();
export function etaText(row, frac) {
  const now = Date.now(), s = etaSamples.get(row.id);
  if (!s || frac < s.f) { etaSamples.set(row.id, { t: now, f: frac }); return ''; }
  const dt = (now - s.t) / 1000, df = frac - s.f;
  if (dt < 8 || df < 0.02) return '';
  return `≈ ${fmtDuration((1 - frac) * dt / df)} restantes`;
}
export function forgetEta(runningIds) { for (const id of [...etaSamples.keys()]) if (!runningIds.has(id)) etaSamples.delete(id); }
