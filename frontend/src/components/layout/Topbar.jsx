import { useEffect, useRef, useState } from 'preact/hooks';
import { activeJobs, libRows, pending } from '../../state/app.js';
import { navigate, route } from '../../state/router.js';
import { authEnabled, logout } from '../../state/session.js';
import { cycleTheme, theme, THEME_LABEL } from '../../state/theme.js';
import { Icon } from '../ui/Icon.jsx';
import { LINKS, sectionOf } from './Sidebar.jsx';
import './Topbar.css';

const TITLES = Object.fromEntries(LINKS.map(l => [l.page, l.label]));

/** Barre haute commune : fil d’Ariane (retour sur mobile), recherche globale, téléchargements en cours, menu du compte. */
export function Topbar() {
  const { page } = route.value, onSeries = page === 'serie' || page === 'groupe', jobs = activeJobs.value;
  const [q, setQ] = useState(''), [menu, setMenu] = useState(false), menuRef = useRef(null);
  useEffect(() => { setMenu(false); }, [page, route.value.param]);
  useEffect(() => {
    if (!menu) return;
    const close = e => { if (!menuRef.current?.contains(e.target)) setMenu(false); };
    const esc = e => { if (e.key === 'Escape') setMenu(false); };
    document.addEventListener('pointerdown', close); document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('pointerdown', close); document.removeEventListener('keydown', esc); };
  }, [menu]);

  const submit = e => {
    e.preventDefault();
    const v = q.trim(); if (!v) return;
    pending.search = v; setQ(''); navigate('#/decouvrir');
  };
  const section = sectionOf(page), { param } = route.value;
  const row = onSeries ? libRows.value.find(r => page === 'groupe' ? r.group_id === param : r.url === param) : null;
  const seriesTitle = row && (page === 'groupe' ? row.group_title : row.title);
  return (
    <header class="topbar">
      {onSeries && <a class="topbar__back" href="#/bibliotheque" aria-label="Retour à la bibliothèque"><Icon name="back" size={20} /></a>}
      <nav class="topbar__crumb" aria-label="Fil d’Ariane">
        {onSeries
          ? <><a class="topbar__crumb-link" href="#/bibliotheque">Bibliothèque</a><span class="topbar__sep" aria-hidden="true">/</span><span class="topbar__cur" aria-current="page">{seriesTitle || 'Fiche'}</span></>
          : <span class="topbar__cur" aria-current="page">{TITLES[section]}</span>}
      </nav>
      {page !== 'decouvrir' && (
        <form class="topbar__search" role="search" onSubmit={submit}>
          <Icon name="search" size={16} class="topbar__search-icon" />
          <label class="sr-only" for="global-search">Rechercher dans toutes les sources</label>
          <input id="global-search" type="search" value={q} onInput={e => setQ(e.currentTarget.value)} placeholder="Rechercher une série…" autocomplete="off" />
        </form>
      )}
      <div class="topbar__tools">
        <a class="topbar__btn" href="#/telechargements" aria-label={jobs ? `Téléchargements : ${jobs} en cours` : 'Téléchargements'} title="Téléchargements">
          <Icon name="download" size={18} />
          {jobs > 0 && <b class="topbar__count">{jobs}</b>}
        </a>
        <div class="topbar__account" ref={menuRef}>
          <button type="button" class="topbar__avatar" aria-haspopup="menu" aria-expanded={String(menu)} aria-label="Compte et affichage" onClick={() => setMenu(!menu)}>
            <Icon name="settings" size={18} />
          </button>
          {menu && (
            <div class="topbar__menu" role="menu">
              <button type="button" role="menuitem" onClick={cycleTheme}><Icon name="theme" size={16} />Thème : {THEME_LABEL[theme.value]}</button>
              <a role="menuitem" href="#/parametres"><Icon name="settings" size={16} />Paramètres</a>
              {authEnabled.value && <button type="button" role="menuitem" onClick={logout}><Icon name="logout" size={16} />Se déconnecter</button>}
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
