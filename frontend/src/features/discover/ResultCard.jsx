import { Button, MediaCard, Tag } from '../../components/ui/index.js';
import { plural } from '../../lib/util.js';
import { pending } from '../../state/app.js';
import { groupLink, seriesLink } from '../../state/router.js';
import { addAndGroup, addToLibrary, adding, countText, isAdding } from './add.js';

/** Une source d’un résultat : son état, son nombre de chapitres, puis « Voir » et « Ajouter », ou « Ouvrir ». */
function SourceRow({ item, row }) {
  const state = adding.value[item.url], running = state === 'running', grouped = row && row.group_id;
  const count = countText(item, row);
  const status = running ? 'Ajout…' : row ? (grouped ? '✓ Groupée' : '✓ En bibliothèque') : count ? '' : 'Pas encore ajoutée';
  const open = { href: grouped ? groupLink(row.group_id) : seriesLink(item.url), onClick: () => { pending.title = item.title; },
    'aria-label': `${row ? 'Ouvrir' : 'Voir'} la fiche de ${item.title} (${item.source})` };
  return (
    <li class="result__src">
      <span class="result__src-info">
        <span class="result__src-name">{item.source}</span>
        <span class={'result__src-meta' + (row ? ' result__src-meta--ok' : '')}>{[status, count].filter(Boolean).join(' · ')}</span>
      </span>
      <span class="result__src-actions">
        {row
          ? <Button size="sm" variant="secondary" {...open}>{grouped ? 'Fiche unifiée' : 'Ouvrir'}</Button>
          : <>
            <Button size="sm" variant="secondary" iconOnly icon="eye" title="Voir la fiche" {...open} />
            <Button size="sm" iconOnly icon="plus" title="Ajouter à la bibliothèque" disabled={isAdding()} onClick={() => addToLibrary(item)}
              aria-label={`Ajouter ${item.title} (${item.source}) à la bibliothèque`} />
          </>}
      </span>
      {state && !running && <small class="result__src-error" role="alert">{state}</small>}
    </li>
  );
}

/** Résultat de recherche : une série (éventuellement trouvée sur plusieurs sources) et ses sources. */
export function ResultCard({ group: g, index }) {
  const { sources, inLib } = g, multi = sources.length > 1, owned = inLib.filter(Boolean).length;
  const groupIds = new Set(inLib.map(r => r && r.group_id).filter(Boolean));
  const oneEach = g.items.length === sources.length;  // une fiche par source : rassemblement possible
  const canGroup = multi && oneEach && !groupIds.size;
  const cover = (g.items.find(i => i.cover) || {}).cover;
  const summary = [plural(sources.length, 'source', 'sources'), owned > 0 && `${owned} en bibliothèque`].filter(Boolean).join(' · ');
  return (
    <MediaCard class="result" style={{ animationDelay: Math.min(index, 12) * 40 + 'ms' }} highlight={multi}
      cover={{ title: g.title, src: cover }} coverSize="lg" title={g.title}
      tags={<p class="result__summary">{summary}{groupIds.size > 0 && <Tag tone="ok">✓ Groupée dans votre bibliothèque</Tag>}</p>}
      actions={canGroup && (
        <Button size="sm" variant={owned ? 'secondary' : 'primary'} disabled={isAdding()} onClick={() => addAndGroup(g.items)}>
          {inLib.every(Boolean) ? 'Rassembler' : `Ajouter les ${g.items.length} et rassembler`}
        </Button>
      )}>
      <ul class="result__srcs">{g.items.map((item, i) => <SourceRow key={item.url} item={item} row={inLib[i]} />)}</ul>
    </MediaCard>
  );
}
