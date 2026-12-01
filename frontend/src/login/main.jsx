import { render } from 'preact';
import { useEffect, useRef, useState } from 'preact/hooks';
import { AuthLayout } from '../components/layout/AuthLayout.jsx';
import { Alert, Button, Panel, PasswordField } from '../components/ui/index.js';
import '../styles/tokens.css';
import '../styles/base.css';
import { destination } from './destination.js';

/* Page de connexion : envoie le mot de passe, puis revient à la page demandée. */
const back = () => destination(new URLSearchParams(location.search).get('next'), location.origin, location.hash);

function LoginPage() {
  const [password, setPassword] = useState(''), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  const field = useRef(null);
  useEffect(() => {
    fetch('/api/auth/session').then(r => r.ok ? r.json() : null).then(s => {
      if (!s) return;
      if (s.setup_required) location.replace('/setup.html');  // aucun mot de passe encore : assistant
      else if (s.authenticated) location.replace(back());
    }).catch(() => { /* la page reste utilisable */ });
    field.current?.focus();
  }, []);

  async function submit(e) {
    e.preventDefault();
    setError('');
    if (!password) { setError('Saisissez le mot de passe.'); field.current?.focus(); return; }
    setBusy(true);
    try {
      const response = await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ password }) });
      if (response.ok) { location.replace(back()); return; }
      if (response.status === 409) { location.replace('/setup.html'); return; }
      let detail = null;
      try { detail = (await response.json()).detail; } catch { /* réponse non JSON */ }
      setError(detail || `Erreur ${response.status}.`);
      field.current?.select();
    } catch {
      setError('Le serveur ne répond pas.');
    } finally { setBusy(false); }
  }

  return (
    <AuthLayout>
      <Panel as="form" onSubmit={submit} noValidate>
        <h1>Connexion</h1>
        <PasswordField id="password" label="Mot de passe" value={password} onInput={setPassword} inputRef={field} name="password" />
        {error && <Alert>{error}</Alert>}
        <Button type="submit" block disabled={busy}>Se connecter</Button>
      </Panel>
    </AuthLayout>
  );
}

render(<LoginPage />, document.getElementById('app'));
