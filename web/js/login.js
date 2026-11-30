/* Page de connexion : envoie le mot de passe, puis revient à la page demandée. */
const form = document.querySelector('#login-form');
const field = document.querySelector('#password');
const errorBox = document.querySelector('#login-error');
const submit = document.querySelector('#login-submit');

function destination() {
  const next = new URLSearchParams(location.search).get('next') || '/';
  // Seuls les chemins du même site sont acceptés (pas de redirection vers un autre domaine).
  return next.startsWith('/') && !next.startsWith('//') && !next.startsWith('/\\') ? next : '/';
}

function showError(message) {
  errorBox.textContent = message;
  errorBox.hidden = false;
}

fetch('/api/auth/session').then(r => r.json()).then(s => {
  if (s.authenticated) location.replace(destination());
}).catch(() => { /* la page reste utilisable */ });

form.addEventListener('submit', async event => {
  event.preventDefault();
  errorBox.hidden = true;
  if (!field.value) { showError('Saisissez le mot de passe.'); field.focus(); return; }
  submit.disabled = true;
  try {
    const response = await fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password: field.value }),
    });
    if (response.ok) { location.replace(destination()); return; }
    let detail = null;
    try { detail = (await response.json()).detail; } catch { /* réponse non JSON */ }
    showError(detail || `Erreur ${response.status}.`);
    field.select();
  } catch {
    showError('Le serveur ne répond pas.');
  } finally {
    submit.disabled = false;
  }
});
