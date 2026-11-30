import { render } from 'preact';
import { useEffect, useRef, useState } from 'preact/hooks';
import { Brand } from '../components/layout/Brand.jsx';
import { Alert, Button, Field, Panel } from '../components/ui/index.js';
import '../styles/tokens.css';
import '../styles/base.css';
import './login.css';

/* Page de connexion : envoie le mot de passe, puis revient à la page demandée. */
function destination() {
  const next = new URLSearchParams(location.search).get('next') || '/';
  // Seuls les chemins du même site sont acceptés (pas de redirection vers un autre domaine).
  return next.startsWith('/') && !next.startsWith('//') && !next.startsWith('/\\') ? next : '/';
}

function LoginPage() {
  const [password, setPassword] = useState(''), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  const field = useRef(null);
  useEffect(() => {
    fetch('/api/auth/session').then(r => r.json()).then(s => { if (s.authenticated) location.replace(destination()); }).catch(() => { /* la page reste utilisable */ });
  }, []);

  async function submit(e) {
    e.preventDefault();
    setError('');
    if (!password) { setError('Saisissez le mot de passe.'); field.current?.focus(); return; }
    setBusy(true);
    try {
      const response = await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ password }) });
      if (response.ok) { location.replace(destination()); return; }
      let detail = null;
      try { detail = (await response.json()).detail; } catch { /* réponse non JSON */ }
      setError(detail || `Erreur ${response.status}.`);
      field.current?.select();
    } catch {
      setError('Le serveur ne répond pas.');
    } finally { setBusy(false); }
  }

  return (
    <main class="login">
      <Brand tone="light" />
      <Panel as="form" class="login__form" onSubmit={submit} noValidate>
        <h1>Connexion</h1>
        <Field label="Mot de passe" for="password">
          <input ref={field} class="input" id="password" name="password" type="password" autocomplete="current-password" required autoFocus
            value={password} onInput={e => setPassword(e.currentTarget.value)} />
        </Field>
        {error && <Alert>{error}</Alert>}
        <Button type="submit" block disabled={busy}>Se connecter</Button>
      </Panel>
    </main>
  );
}

render(<LoginPage />, document.getElementById('app'));
