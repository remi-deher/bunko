import { signal } from '@preact/signals';

/* ---------- Session : authentification active, origine du mot de passe ---------- */
// { auth, authenticated, setup_required, password_source: 'env' | 'file' | 'none' | null, min_length }
export const session = signal(null);
export const sessionError = signal('');
export const authEnabled = signal(false);

export async function loadSession() {
  try {
    const r = await fetch('/api/auth/session');
    if (!r.ok) {
      sessionError.value = `Impossible de vérifier l’état de la session (erreur ${r.status}).`;
      return;
    }
    const s = await r.json();
    sessionError.value = '';
    session.value = s; authEnabled.value = !!s.auth;
  } catch {
    sessionError.value = 'Impossible de joindre le serveur pour vérifier la session.';
  }
}
export async function logout() {
  try { await fetch('/api/auth/logout', { method: 'POST' }); } finally { location.assign('/login.html'); }
}
