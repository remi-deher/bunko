import { sseConnected } from '../../lib/sse.js';
import { activeJobs, libRows, sources } from '../../state/app.js';
import { route, seriesLink } from '../../state/router.js';
import { collapsed, toggleSidebar } from '../../state/shell.js';
import { S, revision } from '../../lib/store.js';
import { Icon } from '../ui/Icon.jsx';
import { Cover } from '../ui/Cover.jsx';
import { plural } from '../../lib/util.js';
import { Brand } from './Brand.jsx';
import './Sidebar.css';

export const LINKS = [
  { page: 'decouvrir', label: 'Découvrir', short: 'Découvrir', icon: 'discover' },
  { page: 'bibliotheque', label: 'Bibliothèque', short: 'Biblio.', icon: 'library' },
  { page: 'telechargements', label: 'Téléchargements', short: 'Activité', icon: 'download' },
  { page: 'parametres', label: 'Paramètres', short: 'Réglages', icon: 'settings' },
];
// La fiche d’une série appartient à la bibliothèque dans la navigation.
export const sectionOf = page => page === 'serie' || page === 'groupe' ? 'bibliotheque' : page;

// Dernière série lue, pour reprendre en un clic depuis n’importe quelle page.
function lastRead() {
  revision.value;
  let best = null;
  for (const row of libRows.value) {
    const p = S.progress[row.url];
    if (p && (!best || p.ts > best.p.ts)) best = { row, p };
  }
  return best;
}

function ResumeCard() {
  const last = lastRead();
  if (!last) return null;
  const { row, p } = last, label = p.chapter ? `Chapitre ${p.chapter}` : 'Reprendre';
  return (
    <a class="side-resume" href={seriesLink(row.url)} title={`Reprendre ${row.title}`} aria-label={`Reprendre la lecture de ${row.title}`}>
      <span class="side-resume__label">Reprendre</span>
      <span class="side-resume__row">
        <Cover title={row.title} src={row.cover} size="xs" />
        <span class="side-resume__text"><b>{row.title}</b><small>{label}</small></span>
      </span>
    </a>
  );
}

export function Sidebar() {
  const current = sectionOf(route.value.page), jobs = activeJobs.value, rail = collapsed.value;
  return (
    <aside class="sidebar">
      <div class="sidebar__brand"><Brand compact={rail} /></div>
      <nav class="sidebar__nav" aria-label="Navigation principale">
        {LINKS.map(l => (
          <a key={l.page} class="nav-link" href={'#/' + l.page} title={l.label} aria-current={current === l.page ? 'page' : undefined}>
            <Icon name={l.icon} size={20} />
            <span class="nav-link__label">{l.label}</span>
            <span class="nav-link__short" aria-hidden="true">{l.short}</span>
            {l.page === 'telechargements' && jobs > 0 && <b class="nav-link__badge" title={plural(jobs, 'tâche active', 'tâches actives')}>{jobs}</b>}
          </a>
        ))}
      </nav>
      <ResumeCard />
      <div class="sidebar__footer">
        <p class="sidebar__status" title={sources.value.map(s => s.name).join(' · ')}>
          <span class={'sidebar__dot' + (sseConnected.value ? '' : ' sidebar__dot--off')} aria-hidden="true" />
          <span class="sidebar__status-text">{sseConnected.value ? `Connecté · ${plural(sources.value.length, 'source', 'sources')}` : 'Reconnexion…'}</span>
        </p>
        <button type="button" class="side-collapse" onClick={toggleSidebar} aria-pressed={rail}
          aria-label={rail ? 'Déplier la barre latérale' : 'Replier la barre latérale'} title={rail ? 'Déplier' : 'Replier'}>
          <Icon name={rail ? 'next' : 'back'} size={18} />
        </button>
      </div>
    </aside>
  );
}
