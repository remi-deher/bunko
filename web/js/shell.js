import { S, setSetting } from './store.js';
import { $ } from './util.js';

/* ---------- Thème (auto / clair / sombre) ---------- */
export const THEMES = ['auto', 'light', 'dark'], THEME_LABEL = { auto: 'auto', light: 'clair', dark: 'sombre' };
export function applyTheme(t) {
  if (t === 'auto') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
  $('#theme-btn').textContent = '◐ Thème : ' + THEME_LABEL[t];
}
$('#theme-btn').onclick = () => { const next = THEMES[(THEMES.indexOf(S.settings.theme || 'auto') + 1) % 3]; setSetting('theme', next); applyTheme(next); };

/* ---------- Titre de l’onglet (tâches actives, fin de tâche) ---------- */
let pageTitle = 'Rayon — votre bibliothèque', activeJobs = 0, attention = false;
export function renderTitle() { document.title = (attention ? '✓ ' : '') + (activeJobs ? `(${activeJobs}) ` : '') + pageTitle; }
export function setPageTitle(t) { pageTitle = t; renderTitle(); }
document.addEventListener('visibilitychange', () => { if (!document.hidden) { attention = false; renderTitle(); } });
export function setActiveJobs(n) { activeJobs = n; renderTitle(); }
export function setAttention(v) { attention = v; renderTitle(); }
