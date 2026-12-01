import { useEffect } from 'preact/hooks';
import { Page, Section } from '../../components/layout/Page.jsx';
import { Alert, Button, Icon, Panel, Segmented } from '../../components/ui/index.js';
import { loadSession, logout, session, sessionError } from '../../state/session.js';
import { THEMES, THEME_LABEL, applyTheme, theme } from '../../state/theme.js';
import { setSetting } from '../../lib/store.js';
import { ChangePassword } from './ChangePassword.jsx';
import './settings.css';

function SecurityPanel() {
  const s = session.value, err = sessionError.value;
  if (!s && err) return <Panel><Alert>{err}</Alert></Panel>;
  if (!s) return <Panel><p>Chargement…</p></Panel>;
  if (!s.auth) {
    return (
      <Panel>
        <Alert tone="warning" role="status">
          L’authentification est désactivée (<code>BUNKO_AUTH=off</code>) : toute personne qui atteint le serveur accède à la bibliothèque.
          Retirez cette variable et redémarrez pour choisir un mot de passe.
        </Alert>
      </Panel>
    );
  }
  return (
    <Panel class="settings-panel">
      <div class="settings-panel__intro">
        <h3>Mot de passe</h3>
        <p>Le mot de passe protège l’accès à Bunko. Seule son empreinte est conservée sur le serveur.</p>
      </div>
      {s.password_source === 'env'
        ? <Alert tone="info" role="status">Le mot de passe est imposé par la variable <code>BUNKO_PASSWORD</code> (ou <code>BUNKO_PASSWORD_FILE</code>) : modifiez-la puis redémarrez le serveur pour le changer.</Alert>
        : <ChangePassword min={s.min_length} />}
    </Panel>
  );
}

function SessionPanel() {
  if (!session.value?.auth) return null;
  return (
    <Panel class="settings-panel settings-panel--row">
      <div class="settings-panel__intro">
        <h3>Session</h3>
        <p>Vous restez connecté sur cet appareil jusqu’à la déconnexion ou un changement de mot de passe.</p>
      </div>
      <Button variant="secondary" icon="logout" onClick={logout}>Se déconnecter</Button>
    </Panel>
  );
}

export function SettingsPage() {
  useEffect(() => { loadSession(); }, []);
  return (
    <Page eyebrow="Réglages" title="Paramètres" docTitle="Paramètres — Bunko">
      <Section id="h-security" title={<><Icon name="shield" size={22} /> Sécurité</>}>
        <SecurityPanel />
        <SessionPanel />
      </Section>
      <Section id="h-display" title="Affichage">
        <Panel class="settings-panel settings-panel--row">
          <div class="settings-panel__intro">
            <h3>Thème</h3>
            <p>« Auto » suit le réglage clair ou sombre de votre appareil.</p>
          </div>
          <Segmented label="Thème" value={theme.value} onChange={t => { setSetting('theme', t); applyTheme(t); }}
            options={THEMES.map(t => ({ value: t, label: THEME_LABEL[t][0].toUpperCase() + THEME_LABEL[t].slice(1) }))} />
        </Panel>
      </Section>
    </Page>
  );
}
