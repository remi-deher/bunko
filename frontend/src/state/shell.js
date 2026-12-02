import { signal } from '@preact/signals';

/* ---------- Barre latérale repliée en rail d’icônes (choix mémorisé dans ce navigateur) ---------- */
const KEY = 'bunko:sidebar';
const read = () => { try { return localStorage.getItem(KEY) === 'rail'; } catch { return false; } };
export const collapsed = signal(read());
export function toggleSidebar() {
  collapsed.value = !collapsed.value;
  try { localStorage.setItem(KEY, collapsed.value ? 'rail' : 'full'); } catch { /* stockage indisponible */ }
}
