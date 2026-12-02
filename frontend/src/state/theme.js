import { signal } from '@preact/signals';
import { SETTINGS } from '../lib/contracts.js';
import { THEME_LABEL } from '../lib/labels.js';
import { S, setSetting } from '../lib/store.js';

/* ---------- Thème (auto / clair / sombre) : « auto » suit le système ---------- */
export const THEMES = SETTINGS.theme;
export { THEME_LABEL };
export const THEME_CACHE_KEY = 'bunko:theme';
export const theme = signal('auto');

export function applyTheme(t = S.settings.theme || 'auto') {
  theme.value = THEMES.includes(t) ? t : 'auto';
  if (typeof document !== 'undefined') {
    if (theme.value === 'auto') delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = theme.value;
  }
  try {
    if (typeof localStorage !== 'undefined') {
      if (theme.value === 'auto') localStorage.removeItem(THEME_CACHE_KEY);
      else localStorage.setItem(THEME_CACHE_KEY, theme.value);
    }
  } catch { /* stockage privé indisponible */ }
}
export function cycleTheme() {
  const next = THEMES[(THEMES.indexOf(theme.value) + 1) % THEMES.length];
  setSetting('theme', next); applyTheme(next);
}
