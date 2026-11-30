import { signal } from '@preact/signals';
import { S, setSetting } from '../lib/store.js';

/* ---------- Thème (auto / clair / sombre) : « auto » suit le système ---------- */
export const THEMES = ['auto', 'light', 'dark'];
export const THEME_LABEL = { auto: 'auto', light: 'clair', dark: 'sombre' };
export const theme = signal('auto');

export function applyTheme(t = S.settings.theme || 'auto') {
  theme.value = THEMES.includes(t) ? t : 'auto';
  if (theme.value === 'auto') delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme.value;
}
export function cycleTheme() {
  const next = THEMES[(THEMES.indexOf(theme.value) + 1) % THEMES.length];
  setSetting('theme', next); applyTheme(next);
}
