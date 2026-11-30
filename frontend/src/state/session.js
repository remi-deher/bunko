import { signal } from '@preact/signals';

/* ---------- Session : authentification active, origine du mot de passe ---------- */
// { auth, authenticated, setup_required, password_source: 'env' | 'file' | 'none' | null, min_length }
export const session = signal(null);
export const authEnabled = signal(false);

export async function loadSession() {
  try {
    const s = await fetch('/api/auth/session').then(r => r.json());
    session.value = s; authEnabled.value = !!s.auth;
  } catch { /* bouton de déconnexion resté masqué */ }
}
export async function logout() {
  try { await fetch('/api/auth/logout', { method: 'POST' }); } finally { location.assign('/login.html'); }
}
