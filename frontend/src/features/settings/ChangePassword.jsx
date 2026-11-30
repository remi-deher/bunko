import { useState } from 'preact/hooks';
import { Alert, Button, PasswordField, StatusText } from '../../components/ui/index.js';
import { post } from '../../lib/api.js';
import { MISMATCH, MIN_LENGTH, passwordProblem } from '../../lib/password.js';

/** Changement du mot de passe : l’actuel, le nouveau et sa confirmation. Les autres appareils sont déconnectés. */
export function ChangePassword({ min = MIN_LENGTH }) {
  const empty = { current: '', next: '', confirm: '' };
  const [f, setF] = useState(empty), [tried, setTried] = useState(false), [busy, setBusy] = useState(false);
  const [error, setError] = useState(''), [done, setDone] = useState('');
  const set = key => value => { setF(x => ({ ...x, [key]: value })); setDone(''); };
  const problem = passwordProblem(f.next, f.confirm, min);

  async function submit(e) {
    e.preventDefault();
    setTried(true); setError(''); setDone('');
    if (!f.current) { setError('Saisissez votre mot de passe actuel.'); return; }
    if (problem) return;
    if (f.next === f.current) { setError('Le nouveau mot de passe doit être différent de l’actuel.'); return; }
    setBusy(true);
    try {
      await post('/api/auth/password', { current: f.current, new: f.next });
      setF(empty); setTried(false);
      setDone('Mot de passe modifié. Les autres appareils devront se reconnecter avec le nouveau mot de passe.');
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  return (
    <form class="settings-form" onSubmit={submit} noValidate>
      <PasswordField id="current-password" label="Mot de passe actuel" value={f.current} onInput={set('current')} />
      <PasswordField id="new-password" label="Nouveau mot de passe" autocomplete="new-password" strength value={f.next} onInput={set('next')}
        error={tried && problem && problem !== MISMATCH ? problem : ''}
        hint={`${min} caractères au minimum.`} />
      <PasswordField id="confirm-password" label="Confirmation du nouveau mot de passe" autocomplete="new-password" value={f.confirm} onInput={set('confirm')}
        error={tried && problem === MISMATCH ? problem : ''} />
      {error && <Alert>{error}</Alert>}
      <StatusText>{done}</StatusText>
      <div><Button type="submit" disabled={busy}>Changer le mot de passe</Button></div>
    </form>
  );
}
