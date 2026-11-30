import { signal } from '@preact/signals';

/* ---------- Session : le bouton de déconnexion n’apparaît que si l’accès est protégé ---------- */
export const authEnabled = signal(false);

export function loadSession() {
  fetch('/api/auth/session').then(r => r.json()).then(s => { authEnabled.value = !!s.auth; }).catch(() => { /* bouton resté masqué */ });
}
export async function logout() {
  try { await fetch('/api/auth/logout', { method: 'POST' }); } finally { location.assign('/login.html'); }
}
