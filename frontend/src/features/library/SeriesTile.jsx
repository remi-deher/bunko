import { Button, Cover, Icon, ProgressBar } from '../../components/ui/index.js';
import { fmtSize, plural } from '../../lib/util.js';
import { activeLibrary, libraries, libraryName, pending } from '../../state/app.js';
import { navigate } from '../../state/router.js';
import { entryLink, percentRead } from './entries.js';
import './SeriesTile.css';

// Ouvre la fiche et reprend la lecture là où elle s’est arrêtée.
export function resumeEntry(e) {
  const { r } = e.prog;
  pending.resume = e.group ? e.primary.url : r.url; pending.title = r.title;
  navigate(entryLink(e));
}
export function ResumeButton({ entry: e, variant = 'accent', size = 'sm', class: cls }) {
  return (
    <Button variant={variant} size={size} class={cls} icon="play" aria-label={`Reprendre la lecture de ${e.title}`}
      onClick={ev => { ev.stopPropagation(); resumeEntry(e); }}>
      {e.prog.p.chapter ? `Reprendre · ch. ${e.prog.p.chapter}` : 'Reprendre'}
    </Button>
  );
}

/** Série de la bibliothèque. view : grid (couverture en haut) | list (ligne) | compact (couverture seule). */
export function SeriesTile({ entry: e }) {
  const pct = percentRead(e), stack = e.rows.length > 1;
  return (
    <article class="tile">
      <div class={'tile__cover' + (stack ? ' tile__cover--stack' : '')}>
        <Cover title={e.title} src={e.cover} size="fill">
          {e.fresh > 0 && <span class="tile__new">+{e.fresh}</span>}
          {e.follow && <span class="tile__bell" title="Série suivie"><Icon name="bell" size={14} label="Série suivie" /></span>}
          {e.prog && e.read > 0 && <span class="tile__progress"><i style={{ width: pct + '%' }} /></span>}
        </Cover>
        {e.prog && <div class="tile__overlay"><ResumeButton entry={e} class="tile__resume" /></div>}
      </div>
      <div class="tile__info">
        <h2 class="tile__title"><a href={entryLink(e)}>{e.title}</a></h2>
        <p>{(e.chapters ? plural(e.chapters, 'chapitre', 'chapitres') : 'Chapitres à charger')}{e.fresh > 0 && <b class="tile__fresh">{plural(e.fresh, 'nouveau', 'nouveaux')}</b>}</p>
        <p class="tile__src">{[...e.sources, ...(activeLibrary.value === 'all' && libraries.value.length > 1 ? [libraryName(e.primary.library_id)] : [])].join(' · ')}</p>
      </div>
      <div class="tile__read">
        <ProgressBar value={pct} label={`${pct} % lu`} />
        <span>{pct} % lu</span>
        <span class="tile__books">{e.books ? `${plural(e.books, 'livre', 'livres')} · ${fmtSize(e.size)}` : 'Aucun livre'}</span>
      </div>
    </article>
  );
}
