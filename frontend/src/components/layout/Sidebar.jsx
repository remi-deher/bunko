import { sseConnected } from '../../lib/sse.js';
import { activeJobs, sources } from '../../state/app.js';
import { route } from '../../state/router.js';
import { theme, cycleTheme, THEME_LABEL } from '../../state/theme.js';
import { authEnabled, logout } from '../../state/session.js';
import { Icon } from '../ui/Icon.jsx';
import { plural } from '../../lib/util.js';
import { Brand } from './Brand.jsx';
import './Sidebar.css';

const LINKS = [
  { page: 'decouvrir', label: 'Découvrir', icon: 'discover' },
  { page: 'bibliotheque', label: 'Bibliothèque', icon: 'library' },
  { page: 'telechargements', label: 'Téléchargements', icon: 'download' },
  { page: 'parametres', label: 'Paramètres', icon: 'settings' },
];
// La fiche d’une série appartient à la bibliothèque dans la navigation.
const sectionOf = page => page === 'serie' || page === 'groupe' ? 'bibliotheque' : page;

export function Sidebar() {
  const current = sectionOf(route.value.page), jobs = activeJobs.value;
  return (
    <aside class="sidebar">
      <div class="sidebar__brand"><Brand /></div>
      <nav class="sidebar__nav" aria-label="Navigation principale">
        {LINKS.map(l => (
          <a key={l.page} class="nav-link" href={'#/' + l.page} aria-current={current === l.page ? 'page' : undefined}>
            <Icon name={l.icon} size={20} />
            <span class="nav-link__label">{l.label}</span>
            {l.page === 'telechargements' && jobs > 0 && <b class="nav-link__badge" title={plural(jobs, 'tâche active', 'tâches actives')}>{jobs}</b>}
          </a>
        ))}
      </nav>
      <div class="sidebar__footer">
        <button type="button" class="side-btn" onClick={cycleTheme} title="Changer le thème d’affichage">
          <Icon name="theme" size={16} />Thème : {THEME_LABEL[theme.value]}
        </button>
        {authEnabled.value && <button type="button" class="side-btn side-btn--quiet" onClick={logout}><Icon name="logout" size={16} />Se déconnecter</button>}
        <p class="sidebar__status">
          <span class={'sidebar__dot' + (sseConnected.value ? '' : ' sidebar__dot--off')} aria-hidden="true" />
          {sseConnected.value ? 'Application locale' : 'Reconnexion…'}
        </p>
        {sources.value.length > 0 && <p class="sidebar__sources">{sources.value.map(s => s.name).join(' · ')}</p>}
      </div>
    </aside>
  );
}
