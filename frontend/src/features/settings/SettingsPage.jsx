import { useEffect, useState } from 'preact/hooks';
import { Page } from '../../components/layout/Page.jsx';
import { Alert, Button, Checkbox, Segmented, Select, SettingRow, SettingsGroup, StatusStrip } from '../../components/ui/index.js';
import { loadSession, logout, session, sessionError } from '../../state/session.js';
import { activeSources, sources } from '../../state/app.js';
import { THEMES, THEME_LABEL, applyTheme, theme } from '../../state/theme.js';
import { SETTINGS } from '../../lib/contracts.js';
import { READER_DIRECTION_OPTIONS, READER_FIT_OPTIONS, READER_LAYOUT_OPTIONS } from '../../lib/labels.js';
import { revision, setSetting, setting } from '../../lib/store.js';
import { SORTS, VIEWS } from '../library/entries.js';
import { resetSearch } from '../discover/search.js';
import { ChangePassword } from './ChangePassword.jsx';
import './settings.css';

const NAV = [['h-display', 'Affichage'], ['h-security', 'Sécurité'], ['h-sources', 'Sources'], ['h-libraries', 'Bibliothèques']];
const pick = (options, key) => options.some(o => o.value === setting(key)) ? setting(key) : options[0].value;

// Réglage général de la visionneuse ; une série peut avoir le sien, choisi pendant la lecture.
function ReadingRow({ title, setting_: key, options, auto }) {
  const all = auto ? [{ value: '', label: auto }, ...options] : options;
  return <SettingRow title={title} description="Pour les séries sans réglage propre."
    control={<Select aria-label={title} value={pick(all, key)} options={all} onChange={e => setSetting(key, e.currentTarget.value)} />} />;
}

function DisplayGroup() {
  revision.value;  // se redessine quand un réglage change
  return (
    <SettingsGroup id="h-display" title="Affichage" description="Ces réglages sont enregistrés sur le serveur et suivent votre compte.">
      <SettingRow title="Thème" description="« Auto » suit le réglage clair ou sombre de votre appareil."
        control={<Segmented label="Thème" value={theme.value} onChange={t => { setSetting('theme', t); applyTheme(t); }}
          options={THEMES.map(t => ({ value: t, label: THEME_LABEL[t][0].toUpperCase() + THEME_LABEL[t].slice(1) }))} />} />
      <SettingRow title="Affichage de la bibliothèque" description="La façon dont les séries sont présentées par défaut."
        control={<Segmented label="Affichage de la bibliothèque" value={pick(VIEWS, 'view')} onChange={v => setSetting('view', v)} options={VIEWS} />} />
      <SettingRow title="Tri de la bibliothèque" description="Ordre appliqué à l’ouverture."
        control={<Select aria-label="Tri de la bibliothèque" value={pick(SORTS, 'sort')} options={SORTS} onChange={e => setSetting('sort', e.currentTarget.value)} />} />
      <ReadingRow title="Lecture · affichage" setting_="layout" options={READER_LAYOUT_OPTIONS} auto="D’après le livre" />
      <ReadingRow title="Lecture · sens" setting_="direction" options={READER_DIRECTION_OPTIONS} auto="D’après le livre" />
      <ReadingRow title="Lecture · ajustement" setting_="fit" options={READER_FIT_OPTIONS} />
      <SettingRow title="Lecture · barres" description="La souris en haut ou en bas, ou un clic au centre, les fait réapparaître."
        control={<Checkbox label="Masquer automatiquement" checked={setting('autohide', 'off') === 'on'} onChange={e => setSetting('autohide', e.currentTarget.checked ? 'on' : 'off')} />} />
    </SettingsGroup>
  );
}

function PasswordRow({ s }) {
  const [open, setOpen] = useState(false);
  if (s.password_source === 'env') {
    return (
      <SettingRow title="Mot de passe" description="Imposé par la configuration du serveur.">
        <StatusStrip tone="info">Le mot de passe est imposé par la variable <code>BUNKO_PASSWORD</code> (ou <code>BUNKO_PASSWORD_FILE</code>) : modifiez-la puis redémarrez le serveur pour le changer.</StatusStrip>
      </SettingRow>
    );
  }
  return (
    <SettingRow title="Mot de passe" description="Seule son empreinte est conservée sur le serveur."
      control={<Button variant="secondary" size="sm" aria-expanded={open} onClick={() => setOpen(o => !o)}>{open ? 'Annuler' : 'Modifier'}</Button>}>
      {open && <ChangePassword min={s.min_length} />}
    </SettingRow>
  );
}

function SecurityGroup() {
  const s = session.value, err = sessionError.value;
  let body;
  if (!s && err) body = <SettingRow title="Session indisponible"><Alert>{err}</Alert></SettingRow>;
  else if (!s) body = <SettingRow title="Chargement…" />;
  else if (!s.auth) {
    body = (
      <SettingRow title="Authentification désactivée">
        <StatusStrip tone="warning">
          L’authentification est désactivée (<code>BUNKO_AUTH=off</code>) : toute personne qui atteint le serveur accède à la bibliothèque.
          Retirez cette variable et redémarrez pour choisir un mot de passe.
        </StatusStrip>
      </SettingRow>
    );
  } else {
    body = <>
      <PasswordRow s={s} />
      <SettingRow title="Session" description="Vous restez connecté sur cet appareil jusqu’à la déconnexion ou un changement de mot de passe."
        control={<Button variant="secondary" size="sm" icon="logout" onClick={logout}>Se déconnecter</Button>} />
    </>;
  }
  return <SettingsGroup id="h-security" title="Sécurité" description="Le mot de passe protège l’accès à Bunko.">{body}</SettingsGroup>;
}

function SourcesGroup() {
  revision.value;
  const list = sources.value;
  return (
    <SettingsGroup id="h-sources" title="Sources" description="Choisissez les sources utilisées pour les recherches. Les séries déjà ajoutées restent accessibles.">
      {list.some(src => src.id === 'epsilonsoft') &&
        <SettingRow title={<label for="preview-height">Hauteur des aperçus EpsilonSoft</label>}
          description="Une fenêtre plus haute réduit les défilements et peut utiliser davantage de mémoire. Avec 48 000 px, elle peut grandir jusqu’à 128 000 px pour les chapitres très longs."
          control={<Select id="preview-height" value={setting('preview_height', '48000')}
            options={SETTINGS.preview_height.map(value => ({ value, label: Number(value).toLocaleString('fr-FR') + ' px' }))}
            onChange={e => setSetting('preview_height', e.currentTarget.value)} />} />}
      {list.length
        ? list.map(src => <SettingRow key={src.id} title={src.name} description={src.can_preview ? 'Aperçu en ligne' : 'Téléchargement'} control={<Checkbox label={activeSources().some(s => s.id === src.id) ? 'Active' : 'Inactive'} aria-label={`Activer ${src.name} pour la recherche`} checked={activeSources().some(s => s.id === src.id)} onChange={e => {
          const disabled = new Set((setting('disabled_sources', '')).split(',').filter(Boolean));
          if (e.currentTarget.checked) disabled.delete(src.id); else disabled.add(src.id);
          setSetting('disabled_sources', [...disabled].join(',')); resetSearch();
        }} />} />)
        : <SettingRow title="Aucune source disponible" />}
    </SettingsGroup>
  );
}

function LibrariesGroup() {
  return (
    <SettingsGroup id="h-libraries" title="Bibliothèques" description="Dossiers de stockage et vérification des séries suivies.">
      <SettingRow title="Dossiers et suivi automatique" description="Se règlent depuis la page Bibliothèque."
        control={<Button variant="secondary" size="sm" href="#/bibliotheque">Ouvrir la Bibliothèque</Button>} />
    </SettingsGroup>
  );
}

export function SettingsPage() {
  useEffect(() => { loadSession(); }, []);
  return (
    <Page title="Paramètres" description="Affichage, sécurité et sources de Bunko." docTitle="Paramètres — Bunko">
      <div class="settings-layout">
        <nav class="settings-nav" aria-label="Sections des paramètres">
          {NAV.map(([id, label]) => <a key={id} href={`#${id}`} onClick={e => { e.preventDefault(); document.getElementById(id)?.scrollIntoView({ behavior: 'smooth' }); }}>{label}</a>)}
        </nav>
        <div class="settings-main">
          <DisplayGroup />
          <SecurityGroup />
          <SourcesGroup />
          <LibrariesGroup />
        </div>
      </div>
    </Page>
  );
}
