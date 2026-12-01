import { render } from 'preact';
import { useEffect, useRef, useState } from 'preact/hooks';
import { AuthLayout } from '../components/layout/AuthLayout.jsx';
import { Alert, Button, Panel, PasswordField, Steps } from '../components/ui/index.js';
import { MISMATCH, MIN_LENGTH, passwordProblem } from '../lib/password.js';
import '../styles/tokens.css';
import '../styles/base.css';
import './setup.css';

/* Assistant de premier lancement : tant qu’aucun mot de passe n’existe, toute page mène ici.
   La première personne qui le termine choisit le mot de passe ; ensuite, la page renvoie à l’application. */
const STEPS = ['Bienvenue', 'Mot de passe', 'Terminé'];

function Welcome({ next }) {
  return (
    <Panel as="section" aria-labelledby="setup-title">
      <h1 id="setup-title" tabIndex={-1}>Bienvenue dans Bunko</h1>
      <p>Avant de commencer, choisissez le mot de passe qui protégera l’accès à votre bibliothèque. Il vous sera demandé à chaque nouvelle connexion.</p>
      <ul class="setup__points">
        <li>Il pourra être changé plus tard dans <b>Paramètres › Sécurité</b>.</li>
        <li>Seule une empreinte est conservée sur le serveur, jamais le mot de passe lui-même.</li>
        <li>Terminez cette étape maintenant : tant qu’aucun mot de passe n’est choisi, la première personne qui ouvre cette page peut le définir.</li>
      </ul>
      <Button size="lg" block onClick={next}>Choisir un mot de passe</Button>
    </Panel>
  );
}

function ChoosePassword({ min, done }) {
  const [password, setPassword] = useState(''), [confirm, setConfirm] = useState('');
  const [tried, setTried] = useState(false), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  const first = useRef(null);
  useEffect(() => first.current?.focus(), []);
  const problem = passwordProblem(password, confirm, min);

  async function submit(e) {
    e.preventDefault();
    setTried(true); setError('');
    if (problem) return;
    setBusy(true);
    try {
      const r = await fetch('/api/auth/setup', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ password }) });
      if (r.ok) { done(); return; }
      let detail = null;
      try { detail = (await r.json()).detail; } catch { /* réponse non JSON */ }
      if (r.status === 409) { location.replace('/login.html'); return; }  // quelqu’un l’a déjà défini
      setError(detail || `Erreur ${r.status}.`);
    } catch { setError('Le serveur ne répond pas.'); } finally { setBusy(false); }
  }

  return (
    <Panel as="form" aria-labelledby="setup-title" onSubmit={submit} noValidate>
      <h1 id="setup-title">Choisissez votre mot de passe</h1>
      <PasswordField id="new-password" label="Mot de passe" autocomplete="new-password" strength inputRef={first}
        error={tried && problem && problem !== MISMATCH ? problem : ''}
        hint={`${min} caractères au minimum. Une phrase de plusieurs mots est facile à retenir et difficile à deviner.`}
        value={password} onInput={setPassword} />
      <PasswordField id="confirm-password" label="Confirmation" autocomplete="new-password" value={confirm} onInput={setConfirm}
        error={tried && problem === MISMATCH ? problem : ''} />
      {error && <Alert>{error}</Alert>}
      <Button type="submit" size="lg" block disabled={busy}>Enregistrer le mot de passe</Button>
    </Panel>
  );
}

function Finished() {
  const go = useRef(null);
  useEffect(() => go.current?.focus(), []);
  return (
    <Panel as="section" aria-labelledby="setup-title">
      <h1 id="setup-title">C’est prêt</h1>
      <p>Votre mot de passe est enregistré et vous êtes connecté sur cet appareil. Vous pouvez maintenant chercher vos premières séries.</p>
      <a ref={go} class="btn btn--primary btn--lg btn--block" href="/#/decouvrir">Ouvrir Bunko</a>
    </Panel>
  );
}

function SetupWizard() {
  const [step, setStep] = useState(0), [min, setMin] = useState(MIN_LENGTH), [ready, setReady] = useState(false);
  useEffect(() => {
    fetch('/api/auth/session').then(r => r.ok ? r.json() : null).then(s => {
      if (!s) { setReady(true); return; }
      if (!s.setup_required) { location.replace(s.authenticated ? '/' : '/login.html'); return; }  // déjà configuré
      setMin(s.min_length || MIN_LENGTH); setReady(true);
    }).catch(() => setReady(true));
  }, []);
  if (!ready) return null;
  return (
    <AuthLayout wide>
      <Steps steps={STEPS} current={step} />
      {step === 0 && <Welcome next={() => setStep(1)} />}
      {step === 1 && <ChoosePassword min={min} done={() => setStep(2)} />}
      {step === 2 && <Finished />}
    </AuthLayout>
  );
}

render(<SetupWizard />, document.getElementById('app'));
