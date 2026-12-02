import { render } from 'preact';
import { useEffect, useRef, useState } from 'preact/hooks';
import { AuthLayout } from '../components/layout/AuthLayout.jsx';
import { Alert, Button, PasswordField } from '../components/ui/index.js';
import '../styles/tokens.css';
import '../styles/base.css';
import { getSession, request } from '../lib/api.js';
import { destination } from './destination.js';

/* Page de connexion : envoie le mot de passe, puis revient à la page demandée. */
const back = () => destination(new URLSearchParams(location.search).get('next'), location.origin, location.hash);

function LoginPage() {
  const [password, setPassword] = useState(''), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  const field = useRef(null);
  useEffect(() => {
    getSession().then(s => {  // null : la page reste utilisable
      if (!s) return;
      if (s.setup_required) location.replace('/setup.html');  // aucun mot de passe encore : assistant
      else if (s.authenticated) location.replace(back());
    });
    field.current?.focus();
  }, []);

  async function submit(e) {
    e.preventDefault();
    setError('');
    if (!password) { setError('Saisissez le mot de passe.'); field.current?.focus(); return; }
    setBusy(true);
    try {
      const r = await request('/api/auth/login', { method: 'POST', body: { password } });
      if (r.ok) { location.replace(back()); return; }
      if (r.status === 409) { location.replace('/setup.html'); return; }
      setError(r.detail);
      field.current?.select();
    } catch (err) {
      setError(err.message);
    } finally { setBusy(false); }
  }

  return (
    <AuthLayout>
      <form class="auth__form" onSubmit={submit} noValidate>
        <h1>Connexion</h1>
        <p class="auth__lead">Saisissez le mot de passe de votre bibliothèque.</p>
        <PasswordField id="password" label="Mot de passe" value={password} onInput={setPassword} inputRef={field} name="password" />
        {error && <Alert>{error}</Alert>}
        <Button type="submit" block disabled={busy}>Se connecter</Button>
      </form>
    </AuthLayout>
  );
}

render(<LoginPage />, document.getElementById('app'));
